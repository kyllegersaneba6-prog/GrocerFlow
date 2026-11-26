"""Password verification and revocable, server-side login sessions."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import os
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import AuthSession, User
from inventory_order.models.base import utc_now_naive
from inventory_order.services.accounts import (
    AccountValidationError,
    create_account,
)

SESSION_ABSOLUTE_LIFETIME = timedelta(hours=8)
SESSION_IDLE_LIFETIME = timedelta(minutes=30)
SCRYPT_N = 1 << 14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
_PASSWORD_MIN_LENGTH = 12
_PASSWORD_MAX_LENGTH = 256


class AuthenticationRequired(PermissionError):
    """Raised when an event has no valid authenticated session."""


class AuthorizationDenied(PermissionError):
    """Raised when a valid account does not have the required role."""


class InvalidCredentials(ValueError):
    """Raised with the same message for unknown, inactive, and bad-password accounts."""


class BootstrapError(ValueError):
    """Raised when a CLI account bootstrap request is invalid."""


@dataclass(frozen=True, slots=True)
class Principal:
    """Minimal authenticated identity loaded from the database."""

    user_id: int
    username: str
    role: str


def _derive_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )


def validate_password(password: str) -> None:
    """Enforce the local account password policy without trimming secrets."""
    if not isinstance(password, str) or not (
        _PASSWORD_MIN_LENGTH <= len(password) <= _PASSWORD_MAX_LENGTH
    ):
        raise AccountValidationError(
            "Password must be between 12 and 256 characters."
        )


def hash_password(password: str) -> str:
    """Return a per-password salted scrypt hash using Python's standard library."""
    validate_password(password)
    salt = os.urandom(16)
    digest = _derive_password(password, salt)
    return "$".join(
        (
            "scrypt",
            str(SCRYPT_N),
            str(SCRYPT_R),
            str(SCRYPT_P),
            base64.urlsafe_b64encode(salt).decode("ascii").rstrip("="),
            base64.urlsafe_b64encode(digest).decode("ascii").rstrip("="),
        )
    )


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a stored scrypt hash in constant time; reject unknown formats."""
    if not isinstance(password, str) or not isinstance(encoded_hash, str):
        return False
    try:
        algorithm, n_text, r_text, p_text, salt_text, digest_text = encoded_hash.split("$")
        n, r, p = int(n_text), int(r_text), int(p_text)
        if algorithm != "scrypt" or n != SCRYPT_N or r != SCRYPT_R or p != SCRYPT_P:
            return False
        salt = base64.urlsafe_b64decode(salt_text + "=" * (-len(salt_text) % 4))
        expected = base64.urlsafe_b64decode(
            digest_text + "=" * (-len(digest_text) % 4)
        )
        if len(salt) != 16 or len(expected) != SCRYPT_DKLEN:
            return False
        actual = _derive_password(password, salt)
    except (ValueError, TypeError, UnicodeError):
        return False
    return hmac.compare_digest(actual, expected)


def _session_digest(client_token: str) -> str:
    if not isinstance(client_token, str) or not client_token:
        raise AuthenticationRequired("A valid session is required.")
    return hashlib.sha256(client_token.encode("utf-8")).hexdigest()


def _principal(user: User) -> Principal:
    if user.id is None:
        raise RuntimeError("Account must be persisted before use as a principal.")
    return Principal(user_id=user.id, username=user.username, role=user.role)


async def authenticate(
    session: AsyncSession,
    *,
    identifier: str,
    password: str,
    client_token: str,
    now: datetime | None = None,
) -> Principal:
    """Validate credentials and persist a session using only a token digest."""
    normalized = identifier.strip().casefold() if isinstance(identifier, str) else ""
    account = None
    if normalized:
        account = await session.scalar(
            select(User).where(
                or_(User.username == normalized, User.email == normalized)
            )
        )

    password_valid = False
    if isinstance(password, str) and len(password) <= _PASSWORD_MAX_LENGTH:
        if account is None:
            # Perform comparable work for an unknown account to reduce username probing.
            dummy_hash = _DUMMY_PASSWORD_HASH
            await asyncio.to_thread(verify_password, password, dummy_hash)
        else:
            password_valid = await asyncio.to_thread(
                verify_password, password, account.password_hash
            )

    if account is None or not account.is_active or not password_valid:
        raise InvalidCredentials("Username/email or password is incorrect.")

    moment = now or utc_now_naive()
    digest = _session_digest(client_token)
    login_session = await session.get(AuthSession, digest)
    if login_session is None:
        login_session = AuthSession(
            session_token_hash=digest,
            user_id=account.id,
            expires_at=moment + SESSION_ABSOLUTE_LIFETIME,
        )
        login_session.last_seen_at = moment
        session.add(login_session)
    else:
        # A login in the same tab replaces any previous identity bound to that token.
        login_session.user_id = account.id
        login_session.expires_at = moment + SESSION_ABSOLUTE_LIFETIME
        login_session.last_seen_at = moment
        login_session.revoked_at = None
    await session.flush()
    return _principal(account)


async def resolve_session(
    session: AsyncSession,
    *,
    client_token: str,
    now: datetime | None = None,
) -> Principal | None:
    """Resolve and refresh a valid session from the server-provided Reflex token."""
    try:
        digest = _session_digest(client_token)
    except AuthenticationRequired:
        return None

    moment = now or utc_now_naive()
    login_session = await session.get(AuthSession, digest)
    if login_session is None or login_session.revoked_at is not None:
        return None
    if (
        login_session.expires_at <= moment
        or login_session.last_seen_at + SESSION_IDLE_LIFETIME <= moment
    ):
        login_session.revoked_at = moment
        await session.flush()
        return None

    account = await session.get(User, login_session.user_id)
    if account is None or not account.is_active:
        login_session.revoked_at = moment
        await session.flush()
        return None

    login_session.last_seen_at = moment
    await session.flush()
    return _principal(account)


async def require_role(
    session: AsyncSession,
    *,
    client_token: str,
    role: str,
    now: datetime | None = None,
) -> Principal:
    """Re-read persisted identity and role for every protected operation."""
    principal = await resolve_session(session, client_token=client_token, now=now)
    if principal is None:
        raise AuthenticationRequired("Sign in to continue.")
    if principal.role != role:
        raise AuthorizationDenied("This account cannot access that action.")
    return principal


async def revoke_session(
    session: AsyncSession,
    *,
    client_token: str,
    now: datetime | None = None,
) -> None:
    """Revoke the current server-side session, if one exists."""
    try:
        digest = _session_digest(client_token)
    except AuthenticationRequired:
        return
    login_session = await session.get(AuthSession, digest)
    if login_session is not None and login_session.revoked_at is None:
        login_session.revoked_at = now or utc_now_naive()
        await session.flush()


async def create_initial_admin(
    session: AsyncSession,
    *,
    username: str,
    email: str | None,
    password: str,
) -> User:
    """Create the first administrator only; intended for a local CLI bootstrap."""
    existing_admins = await session.scalar(
        select(func.count(User.id)).where(User.role == "admin")
    )
    if existing_admins:
        raise BootstrapError("An administrator already exists; bootstrap is closed.")
    password_hash = await asyncio.to_thread(hash_password, password)
    return await create_account(
        session,
        username=username,
        email=email,
        password_hash=password_hash,
        role="admin",
    )


async def create_demo_user(
    session: AsyncSession,
    *,
    username: str,
    email: str | None,
    password: str,
) -> User:
    """Create a labeled local demo user through a nonpublic CLI only."""
    return await register_user(
        session,
        username=username,
        email=email,
        password=password,
    )


async def register_user(
    session: AsyncSession,
    *,
    username: str,
    email: str | None,
    password: str,
) -> User:
    """Create a public-registration account with a server-assigned User role."""
    validate_password(password)
    password_hash = await asyncio.to_thread(hash_password, password)
    return await create_account(
        session,
        username=username,
        email=email,
        password_hash=password_hash,
        role="user",
    )


# A random dummy verifier prevents an unknown account from skipping scrypt work.
_DUMMY_PASSWORD_HASH = hash_password("dummy-never-a-real-account-password")
