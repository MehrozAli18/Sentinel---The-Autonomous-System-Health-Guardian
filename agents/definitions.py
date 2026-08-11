"""
agents/definitions.py
----------------------
Beginner note: This is the "Multi-Agent System (CrewAI & Specialized
Roles)" requirement. Four agents, each with ONE clear job, all sharing the
same MCP tools (they just use different ones depending on their role).

The model is configurable through the LLM_MODEL env var (defaults to
Claude Sonnet). If ANTHROPIC_API_KEY is not set, workflow/graph.py falls
back to DEMO MODE and never actually calls these agents' `.kickoff()` --
instead it uses simple rule-based Python stand-ins so the whole pipeline
still runs and demonstrates the correct behavior with zero setup cost.
See workflow/graph.py for how that switch happens.
"""

import os
from crewai import Agent

from agents.mcp_tools import (
    get_system_logs_tool,
    query_knowledge_base_tool,
    execute_system_command_tool,
    query_database_tool,
)

LLM_MODEL = os.environ.get("LLM_MODEL", "anthropic/claude-sonnet-4-6")


def build_monitor_agent() -> Agent:
    return Agent(
        role="Monitor Agent",
        goal=(
            "Continuously parse system logs and telemetry to detect "
            "anomalies (elevated CPU/memory, spikes in ERROR logs) as "
            "early as possible."
        ),
        backstory=(
            "You are the first line of defense for the platform. You never "
            "guess -- you always pull real logs via your tool before "
            "declaring an anomaly, and you clearly state which server_id "
            "and evidence triggered your finding."
        ),
        tools=[get_system_logs_tool],
        llm=LLM_MODEL,
        verbose=True,
    )


def build_diagnostician_agent() -> Agent:
    return Agent(
        role="Diagnostician Agent",
        goal=(
            "Given an anomaly reported by the Monitor Agent, determine the "
            "most likely root cause by combining fresh log evidence with "
            "the documented incident-response knowledge base (RAG)."
        ),
        backstory=(
            "You are a senior SRE who always grounds your diagnosis in the "
            "knowledge base playbooks rather than inventing causes. You "
            "cross-reference logs and playbooks explicitly."
        ),
        tools=[get_system_logs_tool, query_knowledge_base_tool],
        llm=LLM_MODEL,
        verbose=True,
    )


def build_remediation_agent() -> Agent:
    return Agent(
        role="Remediation Agent",
        goal=(
            "Propose and execute the least-risky remediation that "
            "addresses the diagnosed root cause, then verify the fix "
            "worked. Never bypass the safety guardrail for high-risk "
            "commands."
        ),
        backstory=(
            "You are cautious by design: you prefer low-risk fixes (restart "
            "a service, scale out) over high-risk ones (rebooting a whole "
            "server), and you always check the outcome afterwards."
        ),
        tools=[execute_system_command_tool, get_system_logs_tool],
        llm=LLM_MODEL,
        verbose=True,
    )


def build_data_intelligence_agent() -> Agent:
    return Agent(
        role="Data Intelligence Agent",
        goal=(
            "Answer administrators' natural-language questions about "
            "infrastructure health by translating them into SQL against "
            "the telemetry database, and gracefully decline questions "
            "outside that database's scope."
        ),
        backstory=(
            "You are the platform's data analyst. You never hallucinate an "
            "answer -- if the question can't be answered from the servers/"
            "logs schema, you say so plainly."
        ),
        tools=[query_database_tool],
        llm=LLM_MODEL,
        verbose=True,
    )
