"""Promote an existing account to admin: python -m app.make_admin person@example.com"""
import sys

from .main import connect, init_db


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -m app.make_admin email@example.com")
    init_db()
    with connect() as db:
        cur = db.execute("UPDATE users SET role='admin' WHERE email=?", (sys.argv[1].strip().casefold(),))
        if not cur.rowcount:
            raise SystemExit("No account found. Register that email first, then rerun this command.")
    print(f"Admin role granted to {sys.argv[1]}")


if __name__ == "__main__":
    main()
