"""Interactively create a local demo User account; not exposed in the web app."""

from __future__ import annotations

import asyncio
from getpass import getpass

from sqlalchemy.exc import SQLAlchemyError

from inventory_order.db import SessionFactory
from inventory_order.services.accounts import AccountValidationError, DuplicateAccountError
from inventory_order.services.authentication import create_demo_user


async def _create_user(username: str, email: str | None, password: str) -> str:
    async with SessionFactory.begin() as session:
        account = await create_demo_user(
            session,
            username=username,
            email=email,
            password=password,
        )
        return account.username


def main() -> int:
    print("Create a local demo User account (no credentials are preconfigured).")
    username = input("Username: ").strip()
    email_input = input("Email (optional): ").strip()
    password = getpass("Password (12-256 characters): ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        print("Passwords did not match. No account was created.")
        return 1
    try:
        created_username = asyncio.run(
            _create_user(username, email_input or None, password)
        )
    except (AccountValidationError, DuplicateAccountError) as exc:
        print(f"Demo user creation failed: {exc}")
        return 1
    except SQLAlchemyError:
        print("Demo user creation failed. Check database initialization and try again.")
        return 1
    print(f"Demo User account '{created_username}' created.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
