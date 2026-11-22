"""Developer utility: print the tables, columns, indexes and definitions in the SQLite database.

Run from the backend folder:  python scripts/inspect_schema.py
"""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import Config  # noqa: E402


def sqlite_path() -> str:
    uri = Config.SQLALCHEMY_DATABASE_URI
    prefix = "sqlite:///"
    if not uri.startswith(prefix):
        sys.exit("This utility only supports SQLite databases.")
    return uri[len(prefix):]


def main() -> None:
    db_path = sqlite_path()
    if not Path(db_path).exists():
        sys.exit(f"Database file not found: {db_path}")

    conn = sqlite3.connect(db_path)
    tables = [
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]

    for table in tables:
        print(f"\n=== {table} ===")
        print("columns:")
        for _cid, name, ctype, notnull, _default, pk in conn.execute(
            f"PRAGMA table_info('{table}')"
        ):
            flags = " ".join(f for f in ("PK" if pk else "", "NOT NULL" if notnull else "") if f)
            print(f"  {name:<14} {ctype:<12} {flags}")

        print("indexes:")
        for _seq, name, unique, _origin, _partial in conn.execute(
            f"PRAGMA index_list('{table}')"
        ):
            cols = ", ".join(row[2] for row in conn.execute(f"PRAGMA index_info('{name}')"))
            print(f"  {name}  ({cols}){'  UNIQUE' if unique else ''}")

        print("definition:")
        sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()[0]
        print(sql)

    conn.close()


if __name__ == "__main__":
    main()
    