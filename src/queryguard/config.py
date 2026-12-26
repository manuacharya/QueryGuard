import os
import secrets
from pathlib import Path

ENV_FILE = Path.cwd() / ".env"


def db_params(*, owner: bool = False) -> dict[str, str | int]:
    from dotenv import load_dotenv

    load_dotenv(ENV_FILE)
    user, password_var = (
        ("queryguard_owner", "POSTGRES_PASSWORD")
        if owner
        else ("queryguard_reader", "QUERYGUARD_READER_PASSWORD")
    )
    password = os.getenv(password_var)
    if not password:
        raise ValueError(f"Set {password_var} before connecting to PostgreSQL.")
    return {
        "host": "127.0.0.1",
        "port": int(os.getenv("QUERYGUARD_DB_PORT", "55432")),
        "dbname": "queryguard",
        "user": user,
        "password": password,
        "connect_timeout": 3,
    }


def main() -> None:
    descriptor = os.open(ENV_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as env:
        env.write(f"POSTGRES_PASSWORD={secrets.token_hex(24)}\n")
        env.write(f"QUERYGUARD_READER_PASSWORD={secrets.token_hex(24)}\n")
        env.write("QUERYGUARD_DB_PORT=55432\n")
    print("Created .env with unique local PostgreSQL credentials.")


if __name__ == "__main__":
    main()
