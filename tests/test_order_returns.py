"""User return/refund requests, Admin decisions, and role boundaries."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from reflex.istate.data import SessionData

from inventory_order.models import OrderReturnRequest, Product
from inventory_order.services.authentication import (
    authenticate,
    create_demo_user,
    create_initial_admin,
)
from inventory_order.services.catalog import create_product
from inventory_order.services.checkout import create_order_from_cart
from inventory_order.services.order_returns import (
    InvalidReturnRequestError,
    ReturnRequestAlreadyExistsError,
    ReturnRequestAlreadyReviewedError,
    ReturnRequestNotEligibleError,
    ReturnRequestNotFoundError,
    create_return_refund_request,
    list_admin_return_requests,
    list_user_return_requests,
    review_return_refund_request,
)
from inventory_order.services.orders import set_order_status
from inventory_order.state import admin_orders as admin_orders_state_module
from inventory_order.state import auth as auth_state_module
from inventory_order.state import orders as user_orders_state_module
from inventory_order.state.admin_orders import AdminOrdersState
from inventory_order.state.orders import UserOrdersState

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


async def _completed_order(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    key: str,
) -> tuple[int, int, int, int, int]:
    async with session_factory.begin() as session:
        admin = await create_initial_admin(
            session,
            username=f"return.admin.{key}",
            email=None,
            password="Return Admin Password!",
        )
        buyer = await create_demo_user(
            session,
            username=f"return.buyer.{key}",
            email=None,
            password="Return Buyer Password!",
        )
        other = await create_demo_user(
            session,
            username=f"return.other.{key}",
            email=None,
            password="Return Other Password!",
        )
        product = await create_product(
            session,
            sku=f"RETURN-{key.upper()}",
            name="Return test grocery",
            price_centavos=2500,
            stock=4,
        )
        admin_id, admin_username = admin.id, admin.username
        buyer_id, other_id, product_id = buyer.id, other.id, product.id

    receipt = await create_order_from_cart(
        session_factory,
        user_id=buyer_id,
        quantities={product_id: 1},
        expected_prices={product_id: 2500},
        checkout_key=f"return-checkout-{key}",
    )
    async with session_factory.begin() as session:
        await set_order_status(
            session,
            order_id=receipt.order_id,
            status="completed",
            actor_user_id=admin_id,
            actor_username=admin_username,
            actor_role="admin",
        )
    return buyer_id, other_id, product_id, receipt.order_id, admin_id


def test_user_can_request_once_for_owned_completed_order_and_admin_can_approve(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        buyer_id, other_id, product_id, order_id, _admin_id = await _completed_order(
            session_factory,
            key="approve",
        )
        async with session_factory.begin() as session:
            request = await create_return_refund_request(
                session,
                order_id=order_id,
                owner_user_id=buyer_id,
                reason="The package arrived damaged.",
            )
            request_id = request.id

        async with session_factory() as session:
            buyer_requests = await list_user_return_requests(session, user_id=buyer_id)
            other_requests = await list_user_return_requests(session, user_id=other_id)
            admin_requests = await list_admin_return_requests(session)
            product_after_request = await session.get(Product, product_id)
        assert len(buyer_requests) == 1
        assert buyer_requests[0].order_id == order_id
        assert buyer_requests[0].order_number == admin_requests[0].order_number
        assert buyer_requests[0].status == "pending"
        assert buyer_requests[0].reason == "The package arrived damaged."
        assert other_requests == []
        assert admin_requests[0].customer_username == f"return.buyer.approve"
        assert product_after_request is not None and product_after_request.stock == 3

        with pytest.raises(ReturnRequestAlreadyExistsError):
            async with session_factory.begin() as session:
                await create_return_refund_request(
                    session,
                    order_id=order_id,
                    owner_user_id=buyer_id,
                    reason="I want to submit another request.",
                )

        with pytest.raises(InvalidReturnRequestError, match="reason before rejecting"):
            async with session_factory.begin() as session:
                await review_return_refund_request(
                    session,
                    request_id=request_id,
                    decision="rejected",
                    admin_note="",
                    reviewer_username="returns.admin",
                )

        async with session_factory.begin() as session:
            reviewed = await review_return_refund_request(
                session,
                request_id=request_id,
                decision="approved",
                admin_note="Approved for offline follow-up.",
                reviewer_username="returns.admin",
            )
            assert reviewed.status == "approved"
            assert reviewed.reviewed_by_username_snapshot == "returns.admin"
            assert reviewed.reviewed_at is not None

        with pytest.raises(ReturnRequestAlreadyReviewedError):
            async with session_factory.begin() as session:
                await review_return_refund_request(
                    session,
                    request_id=request_id,
                    decision="rejected",
                    admin_note="Second decision attempt.",
                    reviewer_username="returns.admin",
                )

        async with session_factory() as session:
            product_after_approval = await session.get(Product, product_id)
            saved = await session.get(OrderReturnRequest, request_id)
        assert product_after_approval is not None and product_after_approval.stock == 3
        assert saved is not None and saved.status == "approved"

    run(scenario())


def test_return_requests_require_order_ownership_completion_and_valid_reason(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        buyer_id, other_id, _product_id, completed_order_id, _admin_id = await _completed_order(
            session_factory,
            key="eligibility",
        )
        async with session_factory.begin() as session:
            another_product = await create_product(
                session,
                sku="RETURN-PENDING-1",
                name="Pending grocery",
                price_centavos=500,
                stock=2,
            )
            pending_product_id = another_product.id
        pending_order = await create_order_from_cart(
            session_factory,
            user_id=buyer_id,
            quantities={pending_product_id: 1},
            expected_prices={pending_product_id: 500},
            checkout_key="return-pending-checkout",
        )

        with pytest.raises(ReturnRequestNotFoundError):
            async with session_factory.begin() as session:
                await create_return_refund_request(
                    session,
                    order_id=completed_order_id,
                    owner_user_id=other_id,
                    reason="I do not own this order.",
                )
        with pytest.raises(ReturnRequestNotEligibleError):
            async with session_factory.begin() as session:
                await create_return_refund_request(
                    session,
                    order_id=pending_order.order_id,
                    owner_user_id=buyer_id,
                    reason="This order is not complete.",
                )
        with pytest.raises(InvalidReturnRequestError, match="between 10 and 1000"):
            async with session_factory.begin() as session:
                await create_return_refund_request(
                    session,
                    order_id=completed_order_id,
                    owner_user_id=buyer_id,
                    reason="short",
                )

        async with session_factory() as session:
            requests = list((await session.scalars(select(OrderReturnRequest))).all())
        assert requests == []

    run(scenario())


def test_admin_can_reject_with_a_reason_and_user_can_see_the_decision(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        buyer_id, _other_id, _product_id, order_id, _admin_id = await _completed_order(
            session_factory,
            key="reject",
        )
        async with session_factory.begin() as session:
            request = await create_return_refund_request(
                session,
                order_id=order_id,
                owner_user_id=buyer_id,
                reason="The item is still sealed and in good condition.",
            )
            request_id = request.id
        async with session_factory.begin() as session:
            request = await review_return_refund_request(
                session,
                request_id=request_id,
                decision="rejected",
                admin_note="The order does not meet the return policy.",
                reviewer_username="returns.admin",
            )
        async with session_factory() as session:
            visible_to_owner = await list_user_return_requests(session, user_id=buyer_id)
        assert request.status == "rejected"
        assert visible_to_owner[0].admin_note == "The order does not meet the return policy."
        assert visible_to_owner[0].reviewed_by_username == "returns.admin"
        assert visible_to_owner[0].reviewed_at is not None

    run(scenario())


def test_return_request_and_decision_events_require_the_correct_role(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(user_orders_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(admin_orders_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    class FeedStub:
        async def _publish_user_order_change(self, *, order_id: int) -> bool:
            return True

        async def _publish_admin_change(self) -> bool:
            return True

    async def get_feed(self, state_cls: type[object]) -> FeedStub:
        return FeedStub()

    monkeypatch.setattr(UserOrdersState, "get_state", get_feed)
    monkeypatch.setattr(AdminOrdersState, "get_state", get_feed)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            admin = await create_initial_admin(
                session,
                username="returns.admin",
                email=None,
                password="Returns Admin Password!",
            )
            buyer = await create_demo_user(
                session,
                username="returns.buyer",
                email=None,
                password="Returns Buyer Password!",
            )
            other = await create_demo_user(
                session,
                username="returns.other",
                email=None,
                password="Returns Other Password!",
            )
            product = await create_product(
                session,
                sku="RETURN-ROLE-1",
                name="Role check grocery",
                price_centavos=800,
                stock=2,
            )
            buyer_id, other_id, product_id = buyer.id, other.id, product.id
            await authenticate(
                session,
                identifier=admin.username,
                password="Returns Admin Password!",
                client_token="returns-admin-token",
            )
            await authenticate(
                session,
                identifier=buyer.username,
                password="Returns Buyer Password!",
                client_token="returns-user-token",
            )
            await authenticate(
                session,
                identifier=other.username,
                password="Returns Other Password!",
                client_token="returns-other-token",
            )

        receipt = await create_order_from_cart(
            session_factory,
            user_id=buyer_id,
            quantities={product_id: 1},
            expected_prices={product_id: 800},
            checkout_key="return-role-checkout",
        )
        async with session_factory.begin() as session:
            await set_order_status(
                session,
                order_id=receipt.order_id,
                status="completed",
                actor_user_id=admin.id,
                actor_username=admin.username,
                actor_role=admin.role,
            )

        forged_user_state = UserOrdersState(_reflex_internal_init=True)
        forged_user_state.rx_router_session = SessionData(client_token="returns-other-token")
        forged_user_state.return_request_order_id = receipt.order_id
        forged_user_state.return_request_reason = "Trying to act on another user's order."
        denied_user = await UserOrdersState.submit_return_request.fn(forged_user_state)
        assert denied_user is not None
        async with session_factory() as session:
            assert await session.scalar(select(OrderReturnRequest.id)) is None

        owner_state = UserOrdersState(_reflex_internal_init=True)
        owner_state.rx_router_session = SessionData(client_token="returns-user-token")
        owner_state.return_request_order_id = receipt.order_id
        owner_state.return_request_reason = "The item was not what I expected."
        submitted = await UserOrdersState.submit_return_request.fn(owner_state)
        assert submitted is not None
        async with session_factory() as session:
            request_id = await session.scalar(select(OrderReturnRequest.id))
        assert request_id is not None

        user_as_admin = AdminOrdersState(_reflex_internal_init=True)
        user_as_admin.rx_router_session = SessionData(client_token="returns-user-token")
        user_as_admin.selected_return_request_id = request_id
        denied_admin = await AdminOrdersState.review_return_request.fn(
            user_as_admin,
            "approved",
        )
        assert denied_admin == "/login"

        admin_state = AdminOrdersState(_reflex_internal_init=True)
        admin_state.rx_router_session = SessionData(client_token="returns-admin-token")
        admin_state.selected_return_request_id = request_id
        admin_state.return_review_note = "Approved after review."
        await AdminOrdersState.review_return_request.fn(admin_state, "approved")

        async with session_factory() as session:
            saved = await session.get(OrderReturnRequest, request_id)
            other_user_requests = await list_user_return_requests(session, user_id=other_id)
        assert saved is not None and saved.status == "approved"
        assert other_user_requests == []

    run(scenario())
