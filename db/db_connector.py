"""
db_connector.py
----------------
Beginner note: This file is the ONLY place in the whole project that talks
directly to SQLite. Every other module (agents, MCP server, NL2SQL) goes
through the functions below. That keeps the "database logic" in one place,
which makes the project easier to read and easier to grade.

What this file does:
1. Opens a connection to db/system_telemetry.db
2. Reads the schema automatically (table names + column names) so the rest
   of the app never has to hard-code the schema in three different places.
3. Provides a SAFE query runner that only allows SELECT statements. This is
   what makes "execute_system_command" safe to expose to an LLM: even if
   the model is tricked into generating "DROP TABLE servers", this function
   will refuse to run it.
"""

import sqlite3
import os
from typing import Any

DB_PATH = os.path.join(os.path.dirname(__file__), "system_telemetry.db")


def get_connection() -> sqlite3.Connection:
    """Open a fresh connection. Row factory lets us return dict-like rows."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def get_schema_description() -> str:
    """
    Reads the real schema straight from SQLite (instead of us typing it out
    by hand) and returns a plain-English description like:

        Table: servers
          - server_id (TEXT)
          - hostname (TEXT)
          ...

    This text is fed to the NL2SQL translator so the LLM always knows the
    CURRENT schema, and to the "graceful degradation" check so we can tell
    whether a user's question is even answerable from this database.
    """
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [row["name"] for row in cur.fetchall()]

    lines = []
    for table in tables:
        lines.append(f"Table: {table}")
        cur.execute(f"PRAGMA table_info({table})")
        for col in cur.fetchall():
            lines.append(f"  - {col['name']} ({col['type']})")
    conn.close()
    return "\n".join(lines)


def get_known_tables_and_columns() -> dict[str, list[str]]:
    """Same info as above but as a dict, used for the in-scope/out-of-scope check."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [row["name"] for row in cur.fetchall()]

    schema: dict[str, list[str]] = {}
    for table in tables:
        cur.execute(f"PRAGMA table_info({table})")
        schema[table] = [col["name"] for col in cur.fetchall()]
    conn.close()
    return schema


class UnsafeQueryError(Exception):
    """Raised when something other than a read-only SELECT is attempted."""


def run_safe_query(sql: str) -> list[dict[str, Any]]:
    """
    Executes a SQL string but ONLY if it is a single, read-only SELECT.

    This is a deliberately simple (beginner-readable) guard, not a full SQL
    parser. It blocks the obvious dangerous keywords and multiple statements.
    For a production system you'd use a real SQL parser (e.g. sqlglot) --
    we call that out in the README as a "next step" improvement.
    """
    cleaned = sql.strip().rstrip(";")

    if ";" in cleaned:
        raise UnsafeQueryError("Multiple statements are not allowed.")

    lowered = cleaned.lower()
    if not lowered.startswith("select"):
        raise UnsafeQueryError("Only SELECT statements are allowed (read-only DB access).")

    banned_keywords = [
        "insert", "update", "delete", "drop", "alter",
        "create", "attach", "pragma", "vacuum", "replace",
    ]
    for word in banned_keywords:
        if word in lowered:
            raise UnsafeQueryError(f"Query blocked: contains disallowed keyword '{word}'.")

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(cleaned)
        rows = cur.fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_current_db_load() -> dict[str, Any]:
    """
    Used by the safety guardrail. Looks at the 'servers' table for any
    server that looks like a database server and reports its current
    CPU / memory usage so the Remediation Agent can decide whether it's
    safe to run a high-risk command right now.
    """
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT server_id, hostname, cpu_usage_percent, memory_usage_percent "
        "FROM servers WHERE hostname LIKE '%db%'"
    )
    rows = [dict(row) for row in cur.fetchall()]
    conn.close()
    return {"db_servers": rows}


if __name__ == "__main__":
    # Quick manual test: `python db/db_connector.py`
    print("=== Schema ===")
    print(get_schema_description())
    print("\n=== Sample safe query ===")
    print(run_safe_query("SELECT * FROM servers"))
    print("\n=== Current DB load ===")
    print(get_current_db_load())
