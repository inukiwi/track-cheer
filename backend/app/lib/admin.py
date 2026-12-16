import argparse
import asyncio
import sys
from collections.abc import Sequence

from app.core.database import AsyncSessionLocal, dispose_engine
from app.crud import user as crud_user


async def _find_user(db, identifier: str):
    cleaned = identifier.strip()
    if "@" in cleaned:
        return await crud_user.get_user_by_email(db, cleaned)
    return await crud_user.get_user_by_username(db, cleaned)


async def _run_command(args: argparse.Namespace) -> int:
    try:
        async with AsyncSessionLocal() as db:
            if args.command == "list":
                users = await crud_user.list_users_for_admin(db)
                if not users:
                    print("No users found.")
                    return 0
                print(
                    f"{'USERNAME':<24} {'EMAIL':<34} {'ADMIN':<7} {'ACTIVE':<8} {'VERIFIED':<8}"
                )
                print("-" * 85)
                for user in users:
                    print(
                        f"{user.username:<24} "
                        f"{user.email:<34} "
                        f"{'yes' if user.is_admin else 'no':<7} "
                        f"{'yes' if user.is_active else 'no':<8} "
                        f"{'yes' if user.email_verified else 'no':<8}"
                    )
                return 0

            user = await _find_user(db, args.identifier)
            if user is None:
                print(f"User not found: {args.identifier}", file=sys.stderr)
                return 1

            if args.command == "promote":
                if user.is_admin:
                    print(f"{user.username} ({user.email}) is already an admin.")
                    return 0
                await crud_user.update_user_admin_flags(db, user, is_admin=True)
                print(f"Promoted {user.username} ({user.email}) to admin.")
                return 0

            if args.command == "demote":
                if not user.is_admin:
                    print(f"{user.username} ({user.email}) is not an admin.")
                    return 0
                if user.is_active and not args.force:
                    active_admins = await crud_user.count_active_admins(db)
                    if active_admins <= 1:
                        print(
                            "Refusing to demote the last active admin (pass --force to override).",
                            file=sys.stderr,
                        )
                        return 1
                await crud_user.update_user_admin_flags(db, user, is_admin=False)
                print(f"Demoted {user.username} ({user.email}) from admin.")
                return 0

        return 1
    finally:
        await dispose_engine()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.lib.admin",
        description="Manage Track & Cheer admin users.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="List all users and their admin/active/verified status.")

    promote_p = sub.add_parser("promote", help="Grant admin access to a user.")
    promote_p.add_argument("identifier", help="Username or email address of the user.")

    demote_p = sub.add_parser("demote", help="Revoke admin access from a user.")
    demote_p.add_argument("identifier", help="Username or email address of the user.")
    demote_p.add_argument(
        "--force",
        action="store_true",
        help="Allow demoting even if this is the last active admin.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    return asyncio.run(_run_command(args))


if __name__ == "__main__":
    raise SystemExit(main())
