"""Interactively create the first local administrator account."""

from __future__ import annotations

import asyncio
from getpass import getpass

from sqlalchemy.exc import SQLAlchemyError

from inventory_order.db import SessionFactory
from inventory_order.services.authentication import BootstrapError, create_initial_admin
from inventory_order.services.accounts import AccountValidationError, DuplicateAccountError


async def _create_admin(username: str, email: str | None, password: str) -> str:
    async with SessionFactory.begin() as session:
        account = await create_initial_admin(
            session,
            username=username,
            email=email,
            password=password,
        )
        return account.username


def main() -> int:
    """Prompt for credentials so passwords are not stored in scripts or arguments."""
    print("Create the first GrocerFlow administrator.")
    print("This local bootstrap is disabled after an administrator exists.")
    username = input("Username: ").strip()
    email_input = input("Email (optional): ").strip()
    password = getpass("Password (12-256 characters): ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        print("Passwords did not match. No account was created.")
        return 1
    try:
        created_username = asyncio.run(
            _create_admin(username, email_input or None, password)
        )
    except (BootstrapError, AccountValidationError, DuplicateAccountError) as exc:
        print(f"Admin bootstrap failed: {exc}")
        return 1
    except SQLAlchemyError:
        print("Admin bootstrap failed. Check database initialization and try again.")
        return 1
    print(f"Administrator '{created_username}' created.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
