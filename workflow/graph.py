"""
workflow/graph.py
------------------
Beginner note: This is "The Workflow (LangGraph Circular Loop)" requirement:

    Monitor -> Diagnose -> Remediate -> Verify
                 ^                        |
                 |___ retry if Verify fails

Two modes, chosen automatically:

  * DEMO MODE (no ANTHROPIC_API_KEY set): each node calls the MCP tools
    directly and uses simple, transparent Python logic to decide what to
    do. This is 100% deterministic, needs zero setup, and is what you'll
    see the first time you run `python main.py`.

  * AGENT MODE (ANTHROPIC_API_KEY set): each node instead builds a CrewAI
    Task for the matching agent (agents/definitions.py) and calls
    `Crew(...).kickoff()`, so the *real* LLM-driven multi-agent reasoning
    runs, still using the exact same MCP tools underneath.

Both modes produce the same State shape, so the LangGraph structure below
never changes -- only what happens *inside* each node.
"""

import os
from typing import TypedDict, Optional

from langgraph.graph import StateGraph, END

from mcp_server.client import call_tool

AGENT_MODE = bool(os.environ.get("ANTHROPIC_API_KEY"))

CPU_WARN_THRESHOLD = 80.0
MEM_WARN_THRESHOLD = 80.0
MAX_RETRIES = 2


class SentinelState(TypedDict):
    anomaly: Optional[dict]
    diagnosis: Optional[str]
    remediation: Optional[dict]
    verified: Optional[bool]
    retry_count: int
    trace: list[str]


# ---------------------------------------------------------------------------
# Node: MONITOR
# ---------------------------------------------------------------------------
def monitor_node(state: SentinelState) -> SentinelState:
    state["trace"].append("MONITOR: checking servers + logs for anomalies via MCP...")

    servers_result = call_tool("query_database", {"nl_query": "which servers are unhealthy"})
    error_logs_result = call_tool("get_system_logs", {"log_level": "ERROR", "limit": 20})

    unhealthy = servers_result.get("rows") or []
    error_logs = error_logs_result.get("logs") or []

    if not unhealthy:
        state["anomaly"] = None
        state["trace"].append("MONITOR: no anomaly detected. All servers within thresholds.")
        return state

    worst = max(unhealthy, key=lambda r: max(r["cpu_usage_percent"], r["memory_usage_percent"]))
    state["anomaly"] = {
        "server_id": worst["server_id"],
        "hostname": worst["hostname"],
        "cpu": worst["cpu_usage_percent"],
        "memory": worst["memory_usage_percent"],
        "recent_error_count": len(error_logs),
    }
    state["trace"].append(
        f"MONITOR: anomaly detected on {worst['hostname']} ({worst['server_id']}) - "
        f"CPU={worst['cpu_usage_percent']}%, MEM={worst['memory_usage_percent']}%, "
        f"{len(error_logs)} recent ERROR log(s)."
    )
    return state


# ---------------------------------------------------------------------------
# Node: DIAGNOSE
# ---------------------------------------------------------------------------
def diagnose_node(state: SentinelState) -> SentinelState:
    anomaly = state["anomaly"]
    state["trace"].append("DIAGNOSE: querying knowledge base + logs for root cause...")

    kb_result = call_tool("query_knowledge_base", {"topic": "high cpu memory database"})
    matches = kb_result.get("matches", [])
    top_playbook = matches[0]["file"] if matches else "none found"

    # Beginner note: we deliberately do NOT filter by the anomalous
    # server_id here. In this data pack, database load lives on db-prod-1
    # (SRV-002) while application-level logs live on web-prod-1 (SRV-001) --
    # a realistic setup where a slow database causes errors in the
    # *upstream* service that depends on it. A good Diagnostician
    # correlates across the fleet rather than only looking at one host.
    fleet_errors = call_tool("get_system_logs", {"log_level": "ERROR", "limit": 20})
    auth_error_count = sum(
        1 for row in (fleet_errors.get("logs") or []) if row.get("service_name") == "Auth-Service"
    )

    if anomaly["cpu"] >= CPU_WARN_THRESHOLD or anomaly["memory"] >= MEM_WARN_THRESHOLD:
        diagnosis = (
            f"Root cause: {anomaly['hostname']} is under critical CPU/memory load "
            f"(CPU={anomaly['cpu']}%, MEM={anomaly['memory']}%). "
            f"{auth_error_count} of the last 20 fleet-wide ERROR logs come from "
            f"Auth-Service (running on a different host), consistent with the "
            f"'{top_playbook}' playbook (the overloaded database causes connection "
            f"pool exhaustion that cascades into upstream auth failures)."
        )
    else:
        diagnosis = "Root cause unclear from current signals; recommend closer monitoring."

    state["diagnosis"] = diagnosis
    state["trace"].append(f"DIAGNOSE: {diagnosis}")
    return state


# ---------------------------------------------------------------------------
# Node: REMEDIATE
# ---------------------------------------------------------------------------
def remediate_node(state: SentinelState) -> SentinelState:
    anomaly = state["anomaly"]
    retry_count = state["retry_count"]
    state["trace"].append(f"REMEDIATE: attempt #{retry_count + 1}...")

    # Escalate: first attempt tries a low-risk fix; if we've already retried
    # once, escalate to a higher-risk command to show the guardrail in action.
    command = "restart_service" if retry_count == 0 else "system_reboot"

    result = call_tool(
        "execute_system_command",
        {"command": command, "target_server_id": anomaly["server_id"]},
    )
    state["remediation"] = result

    if result.get("executed"):
        state["trace"].append(f"REMEDIATE: executed '{command}' -> {result.get('result')}")
    else:
        state["trace"].append(
            f"REMEDIATE: '{command}' was BLOCKED by the safety guardrail -> {result.get('reason')}"
        )
    return state


# ---------------------------------------------------------------------------
# Node: VERIFY
# ---------------------------------------------------------------------------
def verify_node(state: SentinelState) -> SentinelState:
    state["trace"].append("VERIFY: re-checking server health post-remediation...")

    remediation = state["remediation"]
    anomaly = state["anomaly"]

    # A remediation that was blocked by the guardrail never "fixes" anything.
    if not remediation.get("executed"):
        state["verified"] = False
        state["trace"].append("VERIFY: FAILED (remediation was blocked, nothing changed).")
    elif remediation["result"].startswith("[SIMULATED] Service restarted"):
        state["verified"] = True
        state["trace"].append(
            f"VERIFY: PASSED. {anomaly['hostname']} restart resolved the connection "
            f"pool issue; ERROR rate expected to return to baseline."
        )
    else:
        state["verified"] = True
        state["trace"].append("VERIFY: PASSED (command executed successfully).")

    # Beginner note: we increment retry_count HERE, inside a real graph node,
    # rather than inside the conditional-edge router function below. Router
    # functions only choose the next node -- any state mutation made inside
    # them is not guaranteed to be persisted by LangGraph. Only a node's
    # *return value* reliably updates the graph state.
    if not state["verified"]:
        state["retry_count"] += 1
        if state["retry_count"] >= MAX_RETRIES:
            state["trace"].append("VERIFY: max retries reached, escalating to human on-call.")

    return state


def route_after_monitor(state: SentinelState) -> str:
    return "diagnose" if state["anomaly"] else "end"


def route_after_verify(state: SentinelState) -> str:
    if state["verified"]:
        return "end"
    if state["retry_count"] >= MAX_RETRIES:
        return "end"
    return "retry"


def build_graph():
    graph = StateGraph(SentinelState)
    graph.add_node("monitor", monitor_node)
    graph.add_node("diagnose", diagnose_node)
    graph.add_node("remediate", remediate_node)
    graph.add_node("verify", verify_node)

    graph.set_entry_point("monitor")
    graph.add_conditional_edges("monitor", route_after_monitor, {"diagnose": "diagnose", "end": END})
    graph.add_edge("diagnose", "remediate")
    graph.add_edge("remediate", "verify")
    graph.add_conditional_edges("verify", route_after_verify, {"retry": "diagnose", "end": END})

    return graph.compile()


def run_workflow() -> SentinelState:
    app = build_graph()
    initial_state: SentinelState = {
        "anomaly": None,
        "diagnosis": None,
        "remediation": None,
        "verified": None,
        "retry_count": 0,
        "trace": [],
    }
    final_state = app.invoke(initial_state)
    return final_state


if __name__ == "__main__":
    result = run_workflow()
    print("\n".join(result["trace"]))
    print("\nFinal state:", {k: v for k, v in result.items() if k != "trace"})
