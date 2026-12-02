"""User-scoped request creation and Admin return/refund decisions."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import (
    Order,
    OrderReturnRequest,
    User,
)
from inventory_order.models.base import utc_now_naive


MIN_REASON_LENGTH = 10
MAX_REASON_LENGTH = 1000
MAX_ADMIN_NOTE_LENGTH = 1000


@dataclass(frozen=True, slots=True)
class UserReturnRequestEntry:
    request_id: int
    order_id: int
    order_number: str
    status: str
    reason: str
    admin_note: str
    requested_at: datetime
    reviewed_at: datetime | None
    reviewed_by_username: str


@dataclass(frozen=True, slots=True)
class AdminReturnRequestEntry:
    request_id: int
    order_id: int
    order_number: str
    customer_username: str
    customer_email: str
    status: str
    reason: str
    admin_note: str
    requested_at: datetime
    reviewed_at: datetime | None
    reviewed_by_username: str


class ReturnRequestError(ValueError):
    """Base error for a return/refund request that cannot be processed."""


class ReturnRequestNotFoundError(ReturnRequestError):
    """The caller cannot access the requested order or request."""


class ReturnRequestNotEligibleError(ReturnRequestError):
    """The order is not eligible for a return/refund request."""


class ReturnRequestAlreadyExistsError(ReturnRequestError):
    """An order already has a return/refund request."""


class ReturnRequestAlreadyReviewedError(ReturnRequestError):
    """The pending request has already been reviewed."""


class InvalidReturnRequestError(ReturnRequestError):
    """A reason, Admin decision, or review note is invalid."""


class ReturnReceiptNotAllowedError(ReturnRequestError):
    """A request is not approved or has already been fully received."""


class InvalidReturnReceiptError(ReturnRequestError):
    """Received items or quantities do not match the saved order."""


async def list_user_return_requests(
    session: AsyncSession,
    *,
    user_id: int,
) -> list[UserReturnRequestEntry]:
    """List only requests attached to orders owned by the authenticated User."""
    result = await session.execute(
        select(OrderReturnRequest, Order.order_number)
        .join(Order, Order.id == OrderReturnRequest.order_id)
        .where(Order.user_id == user_id)
        .order_by(OrderReturnRequest.requested_at.desc(), OrderReturnRequest.id.desc())
    )
    return [
        UserReturnRequestEntry(
            request_id=request.id,
            order_id=request.order_id,
            order_number=order_number,
            status=request.status,
            reason=request.reason,
            admin_note=request.admin_note or "",
            requested_at=request.requested_at,
            reviewed_at=request.reviewed_at,
            reviewed_by_username=request.reviewed_by_username_snapshot or "",
        )
        for request, order_number in result.all()
    ]


async def list_admin_return_requests(
    session: AsyncSession,
    *,
    order_ids: Sequence[int] | None = None,
) -> list[AdminReturnRequestEntry]:
    """List return/refund request details for a caller already authorized as Admin."""
    statement = (
        select(OrderReturnRequest, Order.order_number, User)
        .join(Order, Order.id == OrderReturnRequest.order_id)
        .join(User, User.id == Order.user_id)
        .order_by(OrderReturnRequest.requested_at.desc(), OrderReturnRequest.id.desc())
    )
    if order_ids is not None:
        if not order_ids:
            return []
        statement = statement.where(OrderReturnRequest.order_id.in_(order_ids))
    result = await session.execute(statement)
    return [
        AdminReturnRequestEntry(
            request_id=request.id,
            order_id=request.order_id,
            order_number=order_number,
            customer_username=user.username,
            customer_email=user.email or "",
            status=request.status,
            reason=request.reason,
            admin_note=request.admin_note or "",
            requested_at=request.requested_at,
            reviewed_at=request.reviewed_at,
            reviewed_by_username=request.reviewed_by_username_snapshot or "",
        )
        for request, order_number, user in result.all()
    ]


async def create_return_refund_request(
    session: AsyncSession,
    *,
    order_id: int,
    owner_user_id: int,
    reason: str,
) -> OrderReturnRequest:
    """Create one request for the authenticated owner of a completed order."""
    if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
        raise ReturnRequestNotFoundError("That order is unavailable for return/refund.")
    if isinstance(owner_user_id, bool) or not isinstance(owner_user_id, int) or owner_user_id < 1:
        raise ReturnRequestNotFoundError("That order is unavailable for return/refund.")
    if not isinstance(reason, str):
        raise InvalidReturnRequestError("Explain the reason for the request.")
    normalized_reason = reason.strip()
    if not MIN_REASON_LENGTH <= len(normalized_reason) <= MAX_REASON_LENGTH:
        raise InvalidReturnRequestError(
            f"The reason must be between {MIN_REASON_LENGTH} and {MAX_REASON_LENGTH} characters."
        )

    order = await session.scalar(
        select(Order)
        .where(Order.id == order_id, Order.user_id == owner_user_id)
        .with_for_update()
    )
    if order is None:
        raise ReturnRequestNotFoundError("That order is unavailable for return/refund.")
    if order.status != "completed" or order.is_cancelled:
        raise ReturnRequestNotEligibleError(
            "Only completed, non-cancelled orders can have a return/refund request."
        )

    existing_id = await session.scalar(
        select(OrderReturnRequest.id).where(OrderReturnRequest.order_id == order_id)
    )
    if existing_id is not None:
        raise ReturnRequestAlreadyExistsError(
            "A return/refund request already exists for this order."
        )

    request = OrderReturnRequest(order_id=order_id, reason=normalized_reason)
    session.add(request)
    try:
        await session.flush()
    except IntegrityError as exc:
        # The unique order constraint also closes the simultaneous-submit race.
        raise ReturnRequestAlreadyExistsError(
            "A return/refund request already exists for this order."
        ) from exc
    return request


async def review_return_refund_request(
    session: AsyncSession,
    *,
    request_id: int,
    decision: str,
    admin_note: str,
    reviewer_username: str,
) -> OrderReturnRequest:
    """Approve or reject one pending request without processing money or stock."""
    if isinstance(request_id, bool) or not isinstance(request_id, int) or request_id < 1:
        raise ReturnRequestNotFoundError("That return/refund request was not found.")
    if not isinstance(decision, str) or decision.strip().casefold() not in {
        "approved",
        "rejected",
    }:
        raise InvalidReturnRequestError("Choose Approve or Reject for this request.")
    normalized_decision = decision.strip().casefold()
    if not isinstance(reviewer_username, str) or not 1 <= len(reviewer_username.strip()) <= 64:
        raise InvalidReturnRequestError("The reviewing Admin account is invalid.")
    if not isinstance(admin_note, str):
        raise InvalidReturnRequestError("The review note is invalid.")
    normalized_note = admin_note.strip()
    if len(normalized_note) > MAX_ADMIN_NOTE_LENGTH:
        raise InvalidReturnRequestError(
            f"The review note must be {MAX_ADMIN_NOTE_LENGTH} characters or fewer."
        )
    if normalized_decision == "rejected" and not normalized_note:
        raise InvalidReturnRequestError("Add a reason before rejecting this request.")

    reviewed_at = utc_now_naive()
    result = await session.execute(
        update(OrderReturnRequest)
        .where(
            OrderReturnRequest.id == request_id,
            OrderReturnRequest.status == "pending",
        )
        .values(
            status=normalized_decision,
            admin_note=normalized_note or None,
            reviewed_by_username_snapshot=reviewer_username.strip(),
            reviewed_at=reviewed_at,
        )
    )
    if result.rowcount != 1:
        request = await session.get(OrderReturnRequest, request_id)
        if request is None:
            raise ReturnRequestNotFoundError("That return/refund request was not found.")
        raise ReturnRequestAlreadyReviewedError(
            "This return/refund request has already been reviewed."
        )

    request = await session.get(OrderReturnRequest, request_id, populate_existing=True)
    if request is None:
        raise ReturnRequestNotFoundError("That return/refund request was not found.")
    await session.flush()
    return request
