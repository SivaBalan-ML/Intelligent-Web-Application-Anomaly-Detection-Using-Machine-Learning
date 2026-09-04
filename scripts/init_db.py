"""
Create the database tables and check the connection.

Run this once after configuring .env:

    python -m scripts.init_db
"""

import sys

from sqlalchemy import inspect

from app import config
from app.database import check_connection, create_all_tables, engine


def main() -> int:
    print("Configuration")
    print("-" * 58)
    print(config.describe())
    print()

    print("Checking database connection ...")
    if not check_connection():
        print("\nFAILED to connect to the database.\n")
        print("Things to check:")
        print("  1. Is PostgreSQL running?")
        print("     Windows: check the 'postgresql-x64-18' service is Started.")
        print("  2. Does the database exist? Create it with:")
        print('     & "C:\\Program Files\\PostgreSQL\\18\\bin\\createdb.exe" '
              "-U postgres anomaly_db")
        print("  3. Is DATABASE_URL in your .env file correct "
              "(especially the password)?")
        return 1

    print("  connected OK\n")

    print("Creating tables ...")
    create_all_tables()

    tables = sorted(inspect(engine).get_table_names())
    print(f"  {len(tables)} tables present:")
    for name in tables:
        print(f"    - {name}")

    print("\nDone. Next step:  python -m data_generator.seed --reset")
    return 0


if __name__ == "__main__":
    sys.exit(main())
