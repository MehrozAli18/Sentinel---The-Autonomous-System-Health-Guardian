"""
agents/mcp_tools.py
--------------------
Beginner note: CrewAI agents need their tools defined using the `@tool`
decorator from crewai.tools. Each function below is a thin wrapper that
just calls our MCP client (mcp_server/client.py) -- this is what enforces
"MCP as the only entry point": these are the ONLY functions agents are
given access to, and every one of them goes through MCP.
"""

import json
from crewai.tools import tool

from mcp_server.client import call_tool


@tool("Get System Logs")
def get_system_logs_tool(server_id: str = "", log_level: str = "", limit: int = 50) -> str:
    """Fetch recent system logs, optionally filtered by server_id (e.g. 'SRV-002')
    and/or log_level ('INFO', 'WARN', 'ERROR'). Returns JSON."""
    args = {"limit": limit}
    if server_id:
        args["server_id"] = server_id
    if log_level:
        args["log_level"] = log_level
    return json.dumps(call_tool("get_system_logs", args))


@tool("Query Knowledge Base")
def query_knowledge_base_tool(topic: str) -> str:
    """Search the incident-response knowledge base (RAG) for playbooks
    relevant to a topic, e.g. 'high cpu memory' or 'auth service errors'.
    Returns JSON with matching playbook content."""
    return json.dumps(call_tool("query_knowledge_base", {"topic": topic}))


@tool("Execute System Command")
def execute_system_command_tool(command: str, target_server_id: str = "") -> str:
    """Execute a (simulated) remediation command such as 'restart_service',
    'scale_out', 'clear_cache', or the high-risk 'system_reboot'. High-risk
    commands are automatically blocked if the database is under critical
    load. Returns JSON."""
    args = {"command": command}
    if target_server_id:
        args["target_server_id"] = target_server_id
    return json.dumps(call_tool("execute_system_command", args))


@tool("Query Database (NL2SQL)")
def query_database_tool(nl_query: str) -> str:
    """Ask a natural-language question about servers/logs. Translated to
    SQL and executed read-only. Gracefully reports if the question is out
    of scope of the database schema. Returns JSON."""
    return json.dumps(call_tool("query_database", {"nl_query": nl_query}))


ALL_TOOLS = [
    get_system_logs_tool,
    query_knowledge_base_tool,
    execute_system_command_tool,
    query_database_tool,
]
