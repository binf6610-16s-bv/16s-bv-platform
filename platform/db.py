"""SCRUM-17: open the platform's SQLite database.

The database lives in one file. Its path comes from the PLATFORM_DB environment variable,
or platform/platform.db next to this file. If the file has no tables yet, connect() builds
them from schema.sql, so a fresh checkout starts with an empty, valid database.

    from db import connect
    con = connect()            # foreign keys on, schema built if needed
"""
import os
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA = HERE / "schema.sql"
DEFAULT_PATH = HERE / "platform.db"


def database_path():
    return Path(os.environ.get("PLATFORM_DB", DEFAULT_PATH))


def connect(path=None):
    """Open the database with foreign keys on, building the schema if the file is new."""
    con = sqlite3.connect(str(path or database_path()))
    con.execute("PRAGMA foreign_keys = ON")
    has_tables = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'runs'").fetchone()
    if not has_tables:
        con.executescript(SCHEMA.read_text())
        con.execute("PRAGMA foreign_keys = ON")
    return con
