"""Administrative commands. No public user-registration endpoint is provided."""
import argparse
from getpass import getpass

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select

from app.core.security import hash_password
from app.db.models.user import User
from app.db.session import get_session_factory


def create_user() -> None:
    email = input("Account email: ").strip().lower()
    try:
        email = str(TypeAdapter(EmailStr).validate_python(email)).lower()
    except ValidationError as exc:
        raise SystemExit("Enter a valid account email address") from exc
    role = input("Role [owner/approver/viewer] (default owner): ").strip().lower() or "owner"
    if role not in {"owner", "approver", "viewer"}:
        raise SystemExit("Invalid role")
    password = getpass("Password (minimum 12 characters): ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        raise SystemExit("Passwords do not match")
    factory = get_session_factory()
    with factory() as db:
        if db.scalar(select(User.id).where(User.email == email)) is not None:
            raise SystemExit("An account with that email already exists")
        db.add(User(email=email, password_hash=hash_password(password), role=role))
        db.commit()
    print("Account created.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    parser.add_argument("command", choices=["create-user"])
    args = parser.parse_args()
    if args.command == "create-user":
        create_user()


if __name__ == "__main__":
    main()
