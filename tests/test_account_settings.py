"""Account settings tests for profile edits and password session safety."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from inventory_order.models import AuthSession, User
from inventory_order.services.account_settings import (
    CurrentPasswordIncorrect,
    PasswordConfirmationMismatch,
    PasswordReuseError,
    change_user_password,
    get_user_account_settings,
    update_user_profile,
)
from inventory_order.services.accounts import DuplicateAccountError
from inventory_order.services.authentication import (
    AuthorizationDenied,
    authenticate,
    create_demo_user,
    create_initial_admin,
    resolve_session,
    verify_password,
)

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


def test_profile_update_normalizes_fields_and_requires_current_password(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            account = await create_demo_user(
                session,
                username="settings.user",
                email="old@example.test",
                password="Original Account Password!",
            )
            await create_demo_user(
                session,
                username="other.user",
                email="taken@example.test",
                password="Another Account Password!",
            )
            await authenticate(
                session,
                identifier=account.username,
                password="Original Account Password!",
                client_token="settings-current-tab",
            )

        async with session_factory.begin() as session:
            with pytest.raises(CurrentPasswordIncorrect):
                await update_user_profile(
                    session,
                    client_token="settings-current-tab",
                    current_password="Wrong Current Password!",
                    username="updated.user",
                    email="new@example.test",
                )

        async with session_factory.begin() as session:
            settings = await update_user_profile(
                session,
                client_token="settings-current-tab",
                current_password="Original Account Password!",
                username=" Updated.User ",
                email=" New@Example.Test ",
            )
            assert settings.username == "updated.user"
            assert settings.email == "new@example.test"

        async with session_factory.begin() as session:
            with pytest.raises(DuplicateAccountError):
                await update_user_profile(
                    session,
                    client_token="settings-current-tab",
                    current_password="Original Account Password!",
                    username="updated.user",
                    email="TAKEN@example.test",
                )
            user = await session.scalar(
                select(User).where(User.id == account.id)
            )
            assert user is not None
            assert user.username == "updated.user"
            assert user.email == "new@example.test"

    run(scenario())


def test_password_change_keeps_current_tab_and_revokes_other_sessions(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            account = await create_demo_user(
                session,
                username="password.user",
                email=None,
                password="Original Password For User!",
            )
            await authenticate(
                session,
                identifier=account.username,
                password="Original Password For User!",
                client_token="password-current-tab",
            )
            await authenticate(
                session,
                identifier=account.username,
                password="Original Password For User!",
                client_token="password-other-tab",
            )

        async with session_factory.begin() as session:
            with pytest.raises(PasswordConfirmationMismatch):
                await change_user_password(
                    session,
                    client_token="password-current-tab",
                    current_password="Original Password For User!",
                    new_password="New Password For User Account!",
                    confirmation="Does Not Match Password!",
                )
            with pytest.raises(PasswordReuseError):
                await change_user_password(
                    session,
                    client_token="password-current-tab",
                    current_password="Original Password For User!",
                    new_password="Original Password For User!",
                    confirmation="Original Password For User!",
                )

        async with session_factory.begin() as session:
            await change_user_password(
                session,
                client_token="password-current-tab",
                current_password="Original Password For User!",
                new_password="New Password For User Account!",
                confirmation="New Password For User Account!",
            )

        async with session_factory.begin() as session:
            current = await resolve_session(
                session,
                client_token="password-current-tab",
            )
            other = await resolve_session(
                session,
                client_token="password-other-tab",
            )
            assert current is not None
            assert other is None
            user = await session.get(User, account.id)
            assert user is not None
            assert verify_password(
                "New Password For User Account!",
                user.password_hash,
            )
            assert not verify_password(
                "Original Password For User!",
                user.password_hash,
            )
            sessions = list((await session.scalars(select(AuthSession))).all())
            current_row = next(
                item for item in sessions
                if item.session_token_hash != "password-current-tab"
                and item.revoked_at is None
            )
            assert current_row.user_id == account.id

    run(scenario())


def test_admin_cannot_load_user_account_settings(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            admin = await create_initial_admin(
                session,
                username="settings.admin",
                email=None,
                password="Account Settings Admin Password!",
            )
            await authenticate(
                session,
                identifier=admin.username,
                password="Account Settings Admin Password!",
                client_token="settings-admin-tab",
            )

        async with session_factory.begin() as session:
            with pytest.raises(AuthorizationDenied):
                await get_user_account_settings(
                    session,
                    client_token="settings-admin-tab",
                )

    run(scenario())
