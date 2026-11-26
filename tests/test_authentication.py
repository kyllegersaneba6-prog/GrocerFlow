"""Authentication, role isolation, and logout acceptance tests."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from inventory_order.models import AuthSession
from inventory_order.models.base import utc_now_naive
from reflex.istate.data import SessionData
from inventory_order.services.accounts import AccountValidationError
from inventory_order.services.authentication import (
    AuthenticationRequired,
    AuthorizationDenied,
    BootstrapError,
    InvalidCredentials,
    SESSION_ABSOLUTE_LIFETIME,
    SESSION_IDLE_LIFETIME,
    authenticate,
    create_demo_user,
    create_initial_admin,
    hash_password,
    require_role,
    resolve_session,
    revoke_session,
    verify_password,
)
from inventory_order.state import auth as auth_state_module
from inventory_order.state.admin_orders import AdminOrdersState
from inventory_order.state.auth import (
    AdminInventoryState,
    AuthState,
    UserHomeState,
)

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


def test_password_hash_is_salted_and_verifies() -> None:
    first = hash_password("correct horse battery")
    second = hash_password("correct horse battery")
    assert first.startswith("scrypt$")
    assert first != second
    assert verify_password("correct horse battery", first)
    assert not verify_password("incorrect password", first)
    assert not verify_password("correct horse battery", "legacy-plaintext")
    with pytest.raises(AccountValidationError):
        hash_password("short")


def test_unknown_user_and_bad_password_are_generic_and_create_no_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            account = await create_initial_admin(
                session,
                username="administrator",
                email="admin@example.test",
                password="Correct Horse Battery!",
            )
            assert account.role == "admin"

        messages: list[str] = []
        for identifier, password in (
            ("administrator", "Not the password!"),
            ("missing.account", "Not the password!"),
        ):
            async with session_factory.begin() as session:
                with pytest.raises(InvalidCredentials) as error:
                    await authenticate(
                        session,
                        identifier=identifier,
                        password=password,
                        client_token=f"token-{identifier}",
                    )
                messages.append(str(error.value))

        assert messages[0] == messages[1]
        async with session_factory() as session:
            assert await session.scalar(select(AuthSession)) is None

    run(scenario())


def test_login_session_is_hashed_and_survives_page_reload(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        token = "reflex-server-issued-tab-token"
        async with session_factory.begin() as session:
            account = await create_initial_admin(
                session,
                username="admin.reload",
                email=None,
                password="Reload Test Password!",
            )
            principal = await authenticate(
                session,
                identifier=account.username,
                password="Reload Test Password!",
                client_token=token,
            )
            assert principal.role == "admin"

        async with session_factory() as session:
            stored_session = await session.scalar(select(AuthSession))
            assert stored_session is not None
            assert stored_session.session_token_hash != token
            assert len(stored_session.session_token_hash) == 64

        # Resolving the same framework token in a fresh DB session models a reload.
        async with session_factory.begin() as session:
            reloaded = await resolve_session(session, client_token=token)
        assert reloaded is not None
        assert reloaded.username == "admin.reload"
        assert reloaded.role == "admin"

    run(scenario())


def test_login_event_rejects_bad_password_and_logout_event_revokes_session(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Invoke login/logout handlers directly and model a protected-page reload."""
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            await create_initial_admin(
                session,
                username="admin.handler",
                email=None,
                password="Admin Handler Password!",
            )

        login_state = AuthState(_reflex_internal_init=True)
        login_state.rx_router_session = SessionData(client_token="handler-token")
        result = await AuthState.login.fn(
            login_state,
            {"identifier": "admin.handler", "password": "wrong password!"},
        )
        assert result is None
        assert login_state.auth_status == "checking"
        assert login_state.auth_message == "Username/email or password is incorrect."

        login_redirect = await AuthState.login.fn(
            login_state,
            {"identifier": "admin.handler", "password": "Admin Handler Password!"},
        )
        assert login_redirect == "/admin"
        assert login_state.auth_status == "admin"
        assert login_state.username == "admin.handler"

        # A newly initialized state represents the same browser tab after reload.
        reloaded_state = AuthState(_reflex_internal_init=True)
        reloaded_state.rx_router_session = SessionData(client_token="handler-token")
        await AuthState.route_home.fn(reloaded_state)
        assert reloaded_state.auth_status == "admin"
        assert reloaded_state.username == "admin.handler"

        logout_redirect = await AuthState.logout.fn(reloaded_state)
        assert logout_redirect == "/login"
        assert reloaded_state.auth_status == "anonymous"
        assert reloaded_state.username == ""
        async with session_factory.begin() as session:
            assert await resolve_session(
                session,
                client_token="handler-token",
            ) is None

    run(scenario())


def test_public_registration_creates_only_user_and_account_can_sign_in(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Public signup ignores role input and persists normalized account data."""
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    async def scenario() -> None:
        state = AuthState(_reflex_internal_init=True)
        mismatch = await AuthState.register.fn(
            state,
            {
                "username": "new.customer",
                "email": "Customer@Example.Test",
                "password": "A Secure Signup Password!",
                "confirm_password": "A different password!",
                "role": "admin",
            },
        )
        assert mismatch is None
        assert "do not match" in state.auth_message

        invalid_password = await AuthState.register.fn(
            state,
            {
                "username": "new.customer",
                "email": "Customer@Example.Test",
                "password": "short",
                "confirm_password": "short",
            },
        )
        assert invalid_password is None
        assert "12 and 256" in state.auth_message

        created = await AuthState.register.fn(
            state,
            {
                "username": "New.Customer",
                "email": "Customer@Example.Test",
                "password": "A Secure Signup Password!",
                "confirm_password": "A Secure Signup Password!",
                # Forged mass-assignment fields are not read by the handler.
                "role": "admin",
                "is_admin": True,
            },
        )
        assert created == "/login"
        assert state.auth_message_kind == "success"

        async with session_factory() as session:
            from inventory_order.models import User

            account = await session.scalar(
                select(User).where(User.username == "new.customer")
            )
            assert account is not None
            assert account.role == "user"
            assert account.email == "customer@example.test"
            assert account.password_hash != "A Secure Signup Password!"

        duplicate_email = await AuthState.register.fn(
            state,
            {
                "username": "another.customer",
                "email": "CUSTOMER@example.test",
                "password": "Another Secure Password!",
                "confirm_password": "Another Secure Password!",
                "role": "admin",
            },
        )
        assert duplicate_email is None
        assert "unavailable" in state.auth_message

        state.rx_router_session = SessionData(client_token="registered-customer-token")
        redirect = await AuthState.login.fn(
            state,
            {
                "identifier": "customer@example.test",
                "password": "A Secure Signup Password!",
            },
        )
        assert redirect == "/user"
        assert state.auth_status == "user"
        assert state.username == "new.customer"

    run(scenario())


def test_unauthenticated_users_cannot_access_protected_data(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            with pytest.raises(AuthenticationRequired):
                await require_role(
                    session,
                    client_token="not-logged-in",
                    role="admin",
                )
            with pytest.raises(AuthenticationRequired):
                await require_role(
                    session,
                    client_token="not-logged-in",
                    role="user",
                )

    run(scenario())


def test_admin_and_user_roles_cannot_access_each_others_private_views(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            admin = await create_initial_admin(
                session,
                username="admin.private",
                email=None,
                password="Admin Private Password!",
            )
            user = await create_demo_user(
                session,
                username="user.private",
                email=None,
                password="User Private Password!",
            )
            await authenticate(
                session,
                identifier=admin.username,
                password="Admin Private Password!",
                client_token="admin-tab",
            )
            await authenticate(
                session,
                identifier=user.username,
                password="User Private Password!",
                client_token="user-tab",
            )

        async with session_factory.begin() as session:
            admin_principal = await require_role(
                session,
                client_token="admin-tab",
                role="admin",
            )
            user_principal = await require_role(
                session,
                client_token="user-tab",
                role="user",
            )
            assert admin_principal.user_id == admin.id
            assert user_principal.user_id == user.id

            with pytest.raises(AuthorizationDenied):
                await require_role(session, client_token="user-tab", role="admin")
            with pytest.raises(AuthorizationDenied):
                await require_role(session, client_token="admin-tab", role="user")

    run(scenario())


def test_direct_admin_inventory_and_order_event_guards_reject_user(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Call the actual Reflex Admin events directly with a User session token."""

    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            await create_initial_admin(
                session,
                username="admin.events",
                email=None,
                password="Admin Event Password!",
            )
            user = await create_demo_user(
                session,
                username="user.events",
                email=None,
                password="User Event Password!",
            )
            await authenticate(
                session,
                identifier=user.username,
                password="User Event Password!",
                client_token="forged-direct-event-token",
            )

        # Exercise the registered handler functions themselves, bypassing UI
        # visibility. The role is reloaded from the token-bound database session.
        inventory_state = AdminInventoryState(_reflex_internal_init=True)
        inventory_state.rx_router_session = SessionData(
            client_token="forged-direct-event-token"
        )
        inventory_redirect = await AdminInventoryState.load_inventory.fn(inventory_state)
        assert inventory_redirect == "/user"
        assert inventory_state.auth_status == "user"
        assert inventory_state.view_message == ""

        orders_state = AdminOrdersState(_reflex_internal_init=True)
        orders_state.rx_router_session = SessionData(
            client_token="forged-direct-event-token"
        )
        orders_redirect = await AdminOrdersState.load_orders.fn(orders_state)
        assert orders_redirect == "/user"
        assert orders_state.auth_status == "user"
        assert orders_state.orders_ready is False
        assert orders_state.orders_error == ""

    run(scenario())


def test_direct_private_route_events_keep_roles_separate(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify the page-load handlers themselves reject the opposite role."""
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            admin = await create_initial_admin(
                session,
                username="admin.route",
                email=None,
                password="Admin Route Password!",
            )
            user = await create_demo_user(
                session,
                username="user.route",
                email=None,
                password="User Route Password!",
            )
            await authenticate(
                session,
                identifier=admin.username,
                password="Admin Route Password!",
                client_token="route-admin-token",
            )
            await authenticate(
                session,
                identifier=user.username,
                password="User Route Password!",
                client_token="route-user-token",
            )

        user_on_admin_route = AdminInventoryState(_reflex_internal_init=True)
        user_on_admin_route.rx_router_session = SessionData(
            client_token="route-user-token"
        )
        user_redirect = await AdminInventoryState.load_inventory.fn(user_on_admin_route)
        assert user_redirect == "/user"
        assert user_on_admin_route.auth_status == "user"
        assert user_on_admin_route.view_message == ""

        admin_on_user_route = UserHomeState(_reflex_internal_init=True)
        admin_on_user_route.rx_router_session = SessionData(
            client_token="route-admin-token"
        )
        admin_redirect = await UserHomeState.load_user_home.fn(admin_on_user_route)
        assert admin_redirect == "/admin"
        assert admin_on_user_route.auth_status == "admin"
        assert admin_on_user_route.view_message == ""

    run(scenario())


def test_logout_revokes_session_and_login_for_another_account_isolated(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            admin = await create_initial_admin(
                session,
                username="admin.logout",
                email=None,
                password="Admin Logout Password!",
            )
            await create_demo_user(
                session,
                username="user.logout",
                email=None,
                password="User Logout Password!",
            )
            await authenticate(
                session,
                identifier=admin.username,
                password="Admin Logout Password!",
                client_token="logout-tab",
            )

        async with session_factory.begin() as session:
            await revoke_session(session, client_token="logout-tab")
            assert await resolve_session(session, client_token="logout-tab") is None

        # Logging in as a second user in the same tab replaces the prior session
        # identity, which prevents stale admin role state after account switching.
        async with session_factory.begin() as session:
            principal = await authenticate(
                session,
                identifier="user.logout",
                password="User Logout Password!",
                client_token="logout-tab",
            )
        assert principal.role == "user"
        async with session_factory.begin() as session:
            with pytest.raises(AuthorizationDenied):
                await require_role(session, client_token="logout-tab", role="admin")

    run(scenario())


def test_expired_and_idle_sessions_are_rejected(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        start = utc_now_naive()
        async with session_factory.begin() as session:
            admin = await create_initial_admin(
                session,
                username="admin.expiry",
                email=None,
                password="Admin Expiry Password!",
            )
            # New session for the first token; supplied clock makes boundaries exact.
            await authenticate(
                session,
                identifier=admin.username,
                password="Admin Expiry Password!",
                client_token="idle-expired-token",
                now=start,
            )
            await authenticate(
                session,
                identifier=admin.username,
                password="Admin Expiry Password!",
                client_token="absolute-expired-token",
                now=start,
            )

        async with session_factory.begin() as session:
            assert await resolve_session(
                session,
                client_token="idle-expired-token",
                now=start + SESSION_IDLE_LIFETIME,
            ) is None
            assert await resolve_session(
                session,
                client_token="absolute-expired-token",
                now=start + SESSION_ABSOLUTE_LIFETIME,
            ) is None

    run(scenario())


def test_first_admin_bootstrap_closes_after_admin_exists(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            first = await create_initial_admin(
                session,
                username="first.admin",
                email=None,
                password="First Admin Password!",
            )
            assert first.role == "admin"
            assert verify_password("First Admin Password!", first.password_hash)

        async with session_factory.begin() as session:
            with pytest.raises(BootstrapError):
                await create_initial_admin(
                    session,
                    username="second.admin",
                    email=None,
                    password="Second Admin Password!",
                )

            demo = await create_demo_user(
                session,
                username="local.demo",
                email=None,
                password="Local Demo Password!",
            )
            assert demo.role == "user"
            assert demo.password_hash != "Local Demo Password!"

    run(scenario())
