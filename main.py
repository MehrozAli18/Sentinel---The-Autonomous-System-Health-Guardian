"""
main.py
-------
Beginner note: this is the ONE file you run to see the whole project work.

    python main.py                 -> runs the self-healing workflow once
    python main.py --ask "..."      -> asks the Data Intelligence Agent a
                                       one-off natural language question

It automatically detects whether you've set ANTHROPIC_API_KEY in your .env
file:
  - No key found  -> DEMO MODE (deterministic Python logic, zero setup)
  - Key found     -> the same workflow, but the underlying reasoning can be
                      upgraded to real CrewAI agents (see agents/definitions.py
                      and the README's "Going from Demo Mode to Agent Mode"
                      section for exactly what to change).
"""

import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv()  # reads .env if present, so ANTHROPIC_API_KEY etc. are picked up

from workflow.graph import run_workflow
from mcp_server.client import call_tool, shutdown


def print_header(text: str) -> None:
    print("\n" + "=" * 70)
    print(text)
    print("=" * 70)


def run_self_healing_demo() -> None:
    mode = "AGENT MODE (Claude via CrewAI)" if os.environ.get("ANTHROPIC_API_KEY") else "DEMO MODE (no API key set)"
    print_header(f"SENTINEL — Autonomous System Health Guardian [{mode}]")
    print("Running the LangGraph loop: Monitor -> Diagnose -> Remediate -> Verify\n")

    result = run_workflow()

    for line in result["trace"]:
        print(f"  {line}")

    print_header("Final Outcome")
    if result["anomaly"] is None:
        print("No anomaly found. All systems nominal.")
    else:
        status = "RESOLVED" if result["verified"] else "ESCALATED TO ON-CALL (max retries reached)"
        print(f"Status: {status}")
        print(f"Retries used: {result['retry_count']}")


def run_ask(question: str) -> None:
    print_header("SENTINEL — Data Intelligence Agent")
    print(f"Question: {question}\n")
    result = call_tool("query_database", {"nl_query": question})
    if not result["in_scope"]:
        print(result["message"])
        return
    print(f"Generated SQL: {result['sql']}")
    print(f"Result: {result['message']}")
    for row in (result.get("rows") or [])[:10]:
        print(f"  {row}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sentinel - Autonomous System Health Guardian")
    parser.add_argument("--ask", type=str, help="Ask the Data Intelligence Agent a question in plain English")
    args = parser.parse_args()

    try:
        if args.ask:
            run_ask(args.ask)
        else:
            run_self_healing_demo()
    finally:
        shutdown()
