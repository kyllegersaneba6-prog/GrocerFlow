"""Server-authorized profile and password settings for User accounts."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import AuthSession, User
from inventory_order.models.base import utc_now_naive
from inventory_order.services.accounts import (
    DuplicateAccountError,
    normalize_email,
    normalize_username,
)
from inventory_order.services.authentication import (
    _session_digest,
    hash_password,
    require_role,
    validate_password,
    verify_password,
)


class CurrentPasswordIncorrect(ValueError):
    """Raised when an account settings change cannot be verified."""


class PasswordConfirmationMismatch(ValueError):
    """Raised when the new password and its confirmation differ."""


class PasswordReuseError(ValueError):
    """Raised when a password change reuses the current password."""


@dataclass(frozen=True, slots=True)
class UserAccountSettings:
    """Safe account fields returned to the account settings page."""

    username: str
    email: str | None


async def _user_for_session(
    session: AsyncSession,
    *,
    client_token: str,
) -> User:
    """Resolve a User role from the persisted server session, never from form data."""
    principal = await require_role(
        session,
        client_token=client_token,
        role="user",
    )
    account = await session.get(User, principal.user_id)
    if account is None:
        raise ValueError("The account is unavailable.")
    return account


async def get_user_account_settings(
    session: AsyncSession,
    *,
    client_token: str,
) -> UserAccountSettings:
    """Load the signed-in User's editable profile fields."""
    account = await _user_for_session(session, client_token=client_token)
    return UserAccountSettings(username=account.username, email=account.email)


async def update_user_profile(
    session: AsyncSession,
    *,
    client_token: str,
    current_password: str,
    username: str,
    email: str | None,
) -> UserAccountSettings:
    """Update username/email after checking the current password and uniqueness."""
    account = await _user_for_session(session, client_token=client_token)
    if not isinstance(current_password, str) or not (
        1 <= len(current_password) <= 256
    ) or not await asyncio.to_thread(
        verify_password,
        current_password,
        account.password_hash,
    ):
        raise CurrentPasswordIncorrect("Current password is incorrect.")

    normalized_username = normalize_username(username)
    normalized_email = normalize_email(email)
    duplicate_username = await session.scalar(
        select(User.id).where(
            User.username == normalized_username,
            User.id != account.id,
        )
    )
    if duplicate_username is not None:
        raise DuplicateAccountError("Username is already in use.")
    if normalized_email is not None:
        duplicate_email = await session.scalar(
            select(User.id).where(
                User.email == normalized_email,
                User.id != account.id,
            )
        )
        if duplicate_email is not None:
            raise DuplicateAccountError("Email address is already in use.")

    account.username = normalized_username
    account.email = normalized_email
    await session.flush()
    return UserAccountSettings(username=account.username, email=account.email)


async def change_user_password(
    session: AsyncSession,
    *,
    client_token: str,
    current_password: str,
    new_password: str,
    confirmation: str,
) -> None:
    """Change the password and revoke other sessions while keeping this tab signed in."""
    account = await _user_for_session(session, client_token=client_token)
    if not isinstance(current_password, str) or not (
        1 <= len(current_password) <= 256
    ) or not await asyncio.to_thread(
        verify_password,
        current_password,
        account.password_hash,
    ):
        raise CurrentPasswordIncorrect("Current password is incorrect.")
    if not isinstance(new_password, str) or new_password != confirmation:
        raise PasswordConfirmationMismatch("The new passwords do not match.")
    validate_password(new_password)
    if new_password == current_password:
        raise PasswordReuseError("Choose a password different from your current one.")

    account.password_hash = await asyncio.to_thread(hash_password, new_password)
    current_digest = _session_digest(client_token)
    await session.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == account.id,
            AuthSession.session_token_hash != current_digest,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=utc_now_naive())
    )
    await session.flush()
