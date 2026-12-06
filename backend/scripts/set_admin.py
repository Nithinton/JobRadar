"""Promote or demote a JobRadar user as Admin (is_superuser).

Usage:
    cd backend
    uv run python -m scripts.set_admin --email you@example.com
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.user import User


async def set_admin(identifier: str, demote: bool) -> None:
    async with AsyncSessionLocal() as db:
        stmt = select(User).where((User.email == identifier) | (User.username == identifier))
        user = (await db.execute(stmt)).scalar_one_or_none()
        if not user:
            raise SystemExit(f"User not found: {identifier}")
        user.is_superuser = not demote
        await db.commit()
        print(f"Updated user {user.username} ({user.email}): is_superuser={user.is_superuser}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Grant or revoke Admin (is_superuser) role.")
    parser.add_argument("--user", required=True, help="Username or email address")
    parser.add_argument("--demote", action="store_true", help="Revoke admin role instead of granting")
    args = parser.parse_args()
    asyncio.run(set_admin(args.user.strip(), args.demote))


if __name__ == "__main__":
    main()
