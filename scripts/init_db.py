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
        print("  1. Can this folder be written to? The default database is data/anomaly.db.")
        print("  2. If the project is in OneDrive, make sure OneDrive is running or the")
        print("     folder is set to 'Always keep on this device'.")
        print("  3. If you set DATABASE_URL in .env, check that it is correct.")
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
