"""Account record creation helpers; authentication arrives in Phase 2."""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import User


class AccountValidationError(ValueError):
    """Raised when account fields are invalid."""


class DuplicateAccountError(ValueError):
    """Raised when a normalized username or email is already in use."""


_USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,63}$")


def normalize_username(username: str) -> str:
    """Normalize and validate a username consistently across account actions."""
    if not isinstance(username, str):
        raise AccountValidationError("Username is required.")
    normalized_username = username.strip().casefold()
    if not _USERNAME_PATTERN.fullmatch(normalized_username):
        raise AccountValidationError(
            "Username must be 3-64 characters using letters, digits, '.', '_' or '-'."
        )
    return normalized_username


def normalize_email(email: str | None) -> str | None:
    """Normalize an optional email address and apply the account email rules."""
    if email is None:
        return None
    if not isinstance(email, str):
        raise AccountValidationError("Email address is invalid.")
    normalized_email = email.strip().casefold()
    if not normalized_email:
        return None
    if len(normalized_email) > 255 or "@" not in normalized_email:
        raise AccountValidationError("Email address is invalid.")
    return normalized_email


async def create_account(
    session: AsyncSession,
    *,
    username: str,
    password_hash: str,
    email: str | None = None,
    role: str = "user",
) -> User:
    """Add an account record; callers must supply a password hash, never a password."""
    normalized_username = normalize_username(username)
    if not password_hash or not password_hash.strip():
        raise AccountValidationError("A password hash is required.")
    if role not in {"admin", "user"}:
        raise AccountValidationError("Role must be 'admin' or 'user'.")

    normalized_email = normalize_email(email)

    duplicate_username = await session.scalar(
        select(User.id).where(User.username == normalized_username)
    )
    if duplicate_username is not None:
        raise DuplicateAccountError("Username is already in use.")
    if normalized_email is not None:
        duplicate_email = await session.scalar(
            select(User.id).where(User.email == normalized_email)
        )
        if duplicate_email is not None:
            raise DuplicateAccountError("Email address is already in use.")

    account = User(
        username=normalized_username,
        password_hash=password_hash.strip(),
        email=normalized_email,
        role=role,
    )
    session.add(account)
    await session.flush()
    return account
