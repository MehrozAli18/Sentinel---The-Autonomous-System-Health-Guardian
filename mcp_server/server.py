"""
mcp_server/server.py
---------------------
Beginner note: This file is "The Standardized Gateway" from the spec.

IMPORTANT DESIGN POINT: every agent in this project is FORBIDDEN from
touching the database, the filesystem, or "the system" directly. The ONLY
way any agent can do anything is by calling one of the 4 tools below,
through MCP. This is what the spec means by "the only entry point".

We use FastMCP (from the official `mcp` Python SDK) which lets us turn a
plain Python function into an MCP tool with a single decorator.

Run this file directly to start the server over stdio:
    python -m mcp_server.server

Agents connect to it as an MCP *client* (see mcp_server/client.py), exactly
the way a real external tool (like Claude Desktop) would connect to any
MCP server.
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from mcp.server.fastmcp import FastMCP

from db.db_connector import run_safe_query, UnsafeQueryError
from guardrails.safety import check_command
from nl2sql.translator import translate_and_run

mcp = FastMCP("sentinel-mcp-server")

KB_DIR = os.path.join(os.path.dirname(__file__), "..", "knowledge_base")


@mcp.tool()
def get_system_logs(server_id: str | None = None, log_level: str | None = None, limit: int = 50) -> dict:
    """
    Fetch recent system logs, optionally filtered by server_id and/or
    log_level (INFO/WARN/ERROR). Used by the Monitor Agent to detect
    anomalies and by the Diagnostician Agent to investigate root causes.
    """
    clauses = []
    if server_id:
        clauses.append(f"server_id = '{server_id}'")
    if log_level:
        clauses.append(f"log_level = '{log_level}'")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM logs {where} ORDER BY timestamp DESC LIMIT {int(limit)}"
    try:
        rows = run_safe_query(sql)
        return {"success": True, "sql": sql, "logs": rows}
    except UnsafeQueryError as exc:
        return {"success": False, "error": str(exc)}


@mcp.tool()
def execute_system_command(command: str, target_server_id: str | None = None) -> dict:
    """
    Simulated, READ-ONLY-SAFE command execution used by the Remediation
    Agent (e.g. 'restart_service', 'system_reboot', 'scale_out').
    High-risk commands are automatically checked against the Safety
    Guardrail before being "executed". Nothing is actually run against a
    real machine -- this simulates the effect so the workflow can be
    demoed safely.
    """
    guard = check_command(command)
    if not guard.allowed:
        return {"success": False, "executed": False, "reason": guard.reason}

    # --- Simulated execution ---
    simulated_effects = {
        "restart_service": "Service restarted. Connections re-established.",
        "system_reboot": "Server rebooted successfully.",
        "scale_out": "Additional worker instance provisioned.",
        "kill_all_connections": "All open connections terminated.",
        "clear_cache": "Cache cleared.",
    }
    effect = simulated_effects.get(command, f"Command '{command}' simulated with no specific effect defined.")
    target = target_server_id or "unspecified-target"
    return {
        "success": True,
        "executed": True,
        "reason": guard.reason,
        "result": f"[SIMULATED] {effect} (target: {target})",
    }


@mcp.tool()
def query_knowledge_base(topic: str) -> dict:
    """
    Simple RAG-style lookup used by the Diagnostician Agent. Searches the
    markdown playbooks in knowledge_base/ for the ones most relevant to
    `topic` (e.g. 'high cpu', 'auth errors') using keyword overlap, and
    returns their content so the LLM can ground its root-cause reasoning
    in real documented playbooks instead of guessing.
    """
    topic_words = set(topic.lower().split())
    results = []
    for fname in sorted(os.listdir(KB_DIR)):
        if not fname.endswith(".md"):
            continue
        path = os.path.join(KB_DIR, fname)
        with open(path, "r") as f:
            content = f.read()
        score = sum(1 for w in topic_words if w in content.lower())
        if score > 0 or not results:
            results.append({"file": fname, "relevance_score": score, "content": content})

    results.sort(key=lambda r: r["relevance_score"], reverse=True)
    top = results[:2]
    return {"success": True, "topic": topic, "matches": top}


@mcp.tool()
def query_database(nl_query: str) -> dict:
    """
    NL2SQL entry point used by the Data Intelligence Agent. Translates a
    natural-language question about servers/logs into SQL, runs it
    read-only, and gracefully reports when a question is outside the
    database's scope instead of hallucinating an answer.
    """
    result = translate_and_run(nl_query)
    return {
        "success": True,
        "in_scope": result.in_scope,
        "sql": result.sql,
        "rows": result.rows,
        "message": result.message,
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
