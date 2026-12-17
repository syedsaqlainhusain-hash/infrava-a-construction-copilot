"""Put a mobile number on someone's Infrava profile.

    python -m scripts.set_phone <email> <mobile number>

Needed before they can use Telegram or WhatsApp: that number is how Infrava
knows who they are and which company they belong to.
"""

from __future__ import annotations

import sys

import psycopg

from app.auth import set_phone
from app.db.session import close_pool, connection


def main(email: str, phone: str) -> None:
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT company_id, user_id FROM auth_credentials WHERE lower(email) = lower(%s)",
            (email.strip(),),
        )
        row = cur.fetchone()
    if row is None:
        sys.exit(f"No Infrava user has the email {email}.")
    try:
        digits = set_phone(row["company_id"], row["user_id"], phone)
    except ValueError as exc:
        sys.exit(str(exc))
    except psycopg.errors.UniqueViolation:
        sys.exit("That number is already on another profile.")
    print(f"{email} now has the number +{digits}.")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    try:
        # A number typed with spaces arrives as several arguments.
        main(sys.argv[1], "".join(sys.argv[2:]))
    finally:
        close_pool()
