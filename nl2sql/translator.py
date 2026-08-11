"""
nl2sql/translator.py
---------------------
Beginner note: This is the brain behind "Data Intelligence Agent" and the
query_database(nl_query) MCP tool.

It has TWO modes so the project is easy to demo even without an API key:

1. LLM MODE (used automatically if ANTHROPIC_API_KEY is set in your .env):
   Sends the user's question + the real database schema to Claude and asks
   it to return ONLY a SQL SELECT statement. This is the "real" NL2SQL.

2. DEMO MODE (used automatically if no API key is set):
   A small set of pattern-matching rules that cover common questions like
   "which servers are unhealthy" or "show recent errors". This lets you run
   the whole project and see correct behavior with zero setup, then swap in
   a real API key later without changing any other code.

GRACEFUL DEGRADATION (the requirement from the spec):
Before running ANY generated SQL, we check that every table/column it
references actually exists in the schema. If the user asks something
totally unrelated to the database (e.g. "What is the CEO's favorite
color?"), we never even ask the LLM to guess -- we detect that the
question has no overlap with the schema's vocabulary and return a polite
"I can't answer that from this data" message instead of hallucinating.
"""

import os
import re
from dataclasses import dataclass

from db.db_connector import (
    get_schema_description,
    get_known_tables_and_columns,
    run_safe_query,
    UnsafeQueryError,
)

ANTHROPIC_MODEL = "claude-sonnet-4-6"


@dataclass
class NL2SQLResult:
    in_scope: bool
    sql: str | None
    rows: list[dict] | None
    message: str


def _schema_vocabulary() -> set[str]:
    """All table + column names, lowercased, used for the scope check."""
    schema = get_known_tables_and_columns()
    vocab: set[str] = set()
    for table, columns in schema.items():
        vocab.add(table.lower())
        for col in columns:
            vocab.add(col.lower())
            # also add words split on underscore, e.g. cpu_usage_percent -> cpu, usage, percent
            vocab.update(col.lower().split("_"))
    return vocab


# A short list of words that strongly suggest the question is about our
# domain (servers/logs) even if a schema word isn't used verbatim.
DOMAIN_HINT_WORDS = {
    "server", "servers", "log", "logs", "cpu", "memory", "region",
    "status", "error", "errors", "warning", "warn", "service", "incident",
    "database", "db", "host", "hostname", "usage", "active", "down",
}


def _looks_in_scope(nl_query: str) -> bool:
    """
    Very deliberately simple heuristic: if none of the words in the
    question overlap with our schema vocabulary or domain hint words,
    we treat it as out of scope. This is what prevents hallucination on
    questions like "What is the CEO's favorite color?".
    """
    words = set(re.findall(r"[a-zA-Z]+", nl_query.lower()))
    vocab = _schema_vocabulary() | DOMAIN_HINT_WORDS
    return len(words & vocab) > 0


def _demo_mode_sql(nl_query: str) -> str | None:
    """Tiny rule-based NL2SQL used when no API key is configured."""
    q = nl_query.lower()

    if "unhealthy" in q or ("cpu" in q and ("high" in q or "over" in q)):
        return "SELECT * FROM servers WHERE cpu_usage_percent > 80 OR memory_usage_percent > 80"
    if "all servers" in q or ("list" in q and "server" in q):
        return "SELECT * FROM servers"
    if "recent error" in q or ("error" in q and "log" in q):
        return "SELECT * FROM logs WHERE log_level = 'ERROR' ORDER BY timestamp DESC LIMIT 20"
    if "auth" in q and "error" in q:
        return "SELECT * FROM logs WHERE service_name = 'Auth-Service' AND log_level = 'ERROR' ORDER BY timestamp DESC LIMIT 20"
    if "region" in q:
        return "SELECT region, COUNT(*) as server_count FROM servers GROUP BY region"
    if "average cpu" in q or "avg cpu" in q:
        return "SELECT AVG(cpu_usage_percent) as avg_cpu FROM servers"
    return None


def _llm_mode_sql(nl_query: str) -> str | None:
    """Calls Claude to translate the NL question into a SQL SELECT statement."""
    from langchain_anthropic import ChatAnthropic

    schema = get_schema_description()
    system_prompt = (
        "You translate natural language questions into a single SQLite "
        "SELECT statement. You may ONLY use the tables/columns below. "
        "If the question cannot be answered using this schema, respond "
        "with exactly: NOT_APPLICABLE\n\n"
        f"Schema:\n{schema}\n\n"
        "Rules:\n"
        "- Output ONLY the SQL statement, or NOT_APPLICABLE. No explanation, "
        "no markdown fences.\n"
        "- Never write INSERT/UPDATE/DELETE/DROP -- read-only SELECT only."
    )
    llm = ChatAnthropic(model=ANTHROPIC_MODEL, temperature=0)
    response = llm.invoke(
        [("system", system_prompt), ("human", nl_query)]
    )
    text = response.content.strip().strip("`").strip()
    if text.upper().startswith("NOT_APPLICABLE"):
        return None
    return text


def translate_and_run(nl_query: str) -> NL2SQLResult:
    """
    Main entry point used by the MCP tool `query_database` and by the
    Data Intelligence Agent.
    """
    if not _looks_in_scope(nl_query):
        return NL2SQLResult(
            in_scope=False,
            sql=None,
            rows=None,
            message=(
                "I can only answer questions about this platform's servers "
                "and logs (the data available to me). That question is "
                "outside the scope of the connected database, so I can't "
                "answer it reliably rather than guessing."
            ),
        )

    use_llm = bool(os.environ.get("ANTHROPIC_API_KEY"))

    try:
        sql = _llm_mode_sql(nl_query) if use_llm else _demo_mode_sql(nl_query)
    except Exception as exc:  # network / API errors -> fall back gracefully
        sql = _demo_mode_sql(nl_query)
        if sql is None:
            return NL2SQLResult(
                in_scope=True,
                sql=None,
                rows=None,
                message=f"NL2SQL translation failed ({exc}) and no demo-mode "
                        f"pattern matched this question.",
            )

    if sql is None:
        return NL2SQLResult(
            in_scope=True,
            sql=None,
            rows=None,
            message=(
                "This looks related to our systems, but I couldn't confidently "
                "translate it into a query against the current schema "
                "(servers, logs). Try rephrasing, e.g. 'show unhealthy servers' "
                "or 'recent auth errors'."
            ),
        )

    try:
        rows = run_safe_query(sql)
    except UnsafeQueryError as exc:
        return NL2SQLResult(in_scope=True, sql=sql, rows=None, message=f"Blocked unsafe query: {exc}")

    return NL2SQLResult(
        in_scope=True,
        sql=sql,
        rows=rows,
        message=f"Found {len(rows)} row(s).",
    )


if __name__ == "__main__":
    for q in [
        "Which servers are unhealthy right now?",
        "Show me recent auth errors",
        "What is the CEO's favorite color?",
        "list all servers",
    ]:
        result = translate_and_run(q)
        print(f"\nQ: {q}")
        print(f"  in_scope={result.in_scope} sql={result.sql}")
        print(f"  message={result.message}")
        if result.rows:
            print(f"  rows[:2]={result.rows[:2]}")
