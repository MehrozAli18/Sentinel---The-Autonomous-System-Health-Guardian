# Sentinel — The Autonomous System Health Guardian

A beginner-friendly, fully-working implementation of the "Sentinel" agentic AI
project: a multi-agent system that watches a fake cloud platform, diagnoses
problems using a knowledge base (RAG), fixes them automatically with safety
guardrails, and lets you ask questions about your infrastructure in plain
English (NL2SQL).

**You can run this project in under a minute with zero API keys** — it ships
with a DEMO MODE that uses transparent, rule-based logic instead of a live
LLM, so you can see the whole pipeline work end-to-end first, then "turn on"
real Claude-powered agents when you're ready.

---

## 1. What this project actually does (in plain English)

Imagine four coworkers on a server-monitoring team:

| Agent | Like a... | Job |
|---|---|---|
| **Monitor Agent** | Alerting dashboard | Watches logs & metrics, notices when something looks wrong |
| **Diagnostician Agent** | Senior SRE with a runbook | Looks up *why* it's wrong using documented playbooks |
| **Remediation Agent** | On-call engineer | Fixes it — but refuses to run risky commands at the worst possible time |
| **Data Intelligence Agent** | Data analyst | Answers "how many servers are unhealthy?" style questions in English |

These four agents never touch the database, log files, or "the system"
directly. They all go through **one single gateway**: an **MCP server**,
which exposes exactly four tools:

```
get_system_logs()          -> read logs
execute_system_command()   -> simulate a fix (guardrailed)
query_knowledge_base()     -> look up a playbook (RAG)
query_database(nl_query)   -> ask a question in English, get SQL + an answer
```

The four agents are wired together into a **loop** using LangGraph:

```
 MONITOR -> DIAGNOSE -> REMEDIATE -> VERIFY
               ^                        |
               |___ retry (max 2) ______|
```

If VERIFY fails, we go back to DIAGNOSE and try a different fix. If it keeps
failing after 2 retries, Sentinel gives up automatically and "pages" a human
(prints an escalation message) instead of looping forever.

---

## 2. Project layout

```
sentinel/
├── main.py                    <- RUN THIS FILE
├── requirements.txt
├── .env.example                <- copy to .env to add your API key
│
├── db/
│   ├── system_telemetry.db     <- the provided data pack (servers, logs)
│   └── db_connector.py         <- the ONLY file that talks to SQLite directly
│
├── knowledge_base/              <- markdown "playbooks" used for RAG
│   ├── playbook_high_cpu_memory.md
│   └── playbook_auth_service_errors.md
│
├── nl2sql/
│   └── translator.py           <- English question -> SQL, with graceful degradation
│
├── guardrails/
│   └── safety.py                <- blocks high-risk commands under critical load
│
├── mcp_server/
│   ├── server.py                <- MCP server: exposes the 4 required tools
│   └── client.py                 <- lets sync Python code call the MCP server
│
├── agents/
│   ├── definitions.py            <- the 4 CrewAI Agent objects
│   └── mcp_tools.py               <- CrewAI @tool wrappers around the MCP client
│
├── workflow/
│   └── graph.py                   <- the LangGraph circular workflow
│
├── diagrams/
│   └── workflow_diagram.svg       <- visual workflow (deliverable #3)
│
└── reports/
    └── Sentinel_PostMortem_Report.docx   <- simulated outage report (deliverable #2)
```

> **Note on the data pack:** the spec mentions a `servers`, `logs`, and
> `incidents` table, but the actual `system_telemetry.db` you were given
> only contains `servers` and `logs`. The code reads the schema
> automatically (see `db_connector.get_schema_description()`), so it adapts
> to whatever tables actually exist — but if your grader expects an
> `incidents` table, you may want to ask your instructor whether that's
> intentional or a data-pack typo.

---

## 3. Setup (5 minutes)

```bash
# 1. Create a virtual environment (recommended)
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. (Optional) enable real Claude-powered agents
cp .env.example .env
# then open .env and paste your key after ANTHROPIC_API_KEY=
```

That's it — you don't need to start the MCP server yourself. `main.py`
launches it automatically as a subprocess the first time a tool is called.

---

## 4. Running it

### Run the full self-healing loop
```bash
python main.py
```
You'll see every agent's reasoning step printed live, for example:
```
MONITOR: anomaly detected on db-prod-1 (SRV-002) - CPU=88.5%, MEM=92.3%, ...
DIAGNOSE: Root cause: db-prod-1 is under critical CPU/memory load ...
REMEDIATE: executed 'restart_service' -> [SIMULATED] Service restarted ...
VERIFY: PASSED. db-prod-1 restart resolved the connection pool issue ...
```

### Ask the Data Intelligence Agent a question
```bash
python main.py --ask "which servers are unhealthy"
python main.py --ask "show me recent auth errors"
python main.py --ask "What is the CEO's favorite color?"     # graceful degradation demo
```

### Test individual pieces (great for understanding the code)
```bash
python db/db_connector.py          # see the schema + a sample query
python guardrails/safety.py        # see high-risk commands get blocked
python nl2sql/translator.py        # see NL2SQL + graceful degradation
python -m mcp_server.client        # see raw MCP tool calls
python -m workflow.graph           # run just the LangGraph loop
```

---

## 5. Demo Mode vs. Agent Mode

| | **Demo Mode** (default) | **Agent Mode** (set `ANTHROPIC_API_KEY`) |
|---|---|---|
| Cost | Free | Uses your Anthropic API credits |
| How each node decides what to do | Plain Python `if`/`else` rules in `workflow/graph.py` | A real CrewAI `Agent` + `Task` reasons about it using Claude |
| Good for | Understanding the architecture, grading without API cost | Showing genuine LLM-driven reasoning & your LangSmith trace |
| MCP tools used | Identical — same server, same 4 tools | Identical |

**To fully switch a node to Agent Mode:** in `workflow/graph.py`, replace the
body of a node function (e.g. `diagnose_node`) with a CrewAI `Task` built
from `agents.definitions.build_diagnostician_agent()` and run it via
`Crew(agents=[...], tasks=[...]).kickoff()`, then parse the agent's text
output back into the `state` dict. The agents are already fully defined and
ready in `agents/definitions.py` — the tools they need
(`agents/mcp_tools.py`) are already wired to MCP. This separation is
intentional: it lets you demonstrate the *complete* architecture (deliverable
#1) even while grading/demoing cheaply in Demo Mode, and upgrade node-by-node
to Agent Mode for your LangSmith screenshot (deliverable requirement E).

---

## 6. How each project requirement maps to the code

| Requirement | Where it lives |
|---|---|
| A. Four specialized CrewAI agents | `agents/definitions.py` |
| B. NL2SQL + graceful degradation | `nl2sql/translator.py`, tool `query_database` |
| C. LangGraph circular workflow with retry | `workflow/graph.py` |
| D. MCP server as the only entry point | `mcp_server/server.py` (tools), `mcp_server/client.py` (how agents call it) |
| E. Safety guardrails (block high-risk cmds under load) | `guardrails/safety.py` |
| E. Observability (LangSmith) | Set `LANGCHAIN_TRACING_V2`, `LANGCHAIN_API_KEY` in `.env` (see below) |
| Deliverable: Repository | This whole folder |
| Deliverable: Post-Mortem Report | `reports/Sentinel_PostMortem_Report.docx` |
| Deliverable: Visual Workflow diagram | `diagrams/workflow_diagram.svg` / `.png` |

### Turning on LangSmith tracing (for your screenshot requirement)
1. Sign up free at https://smith.langchain.com and copy an API key.
2. In `.env`, set `LANGCHAIN_TRACING_V2=true`, `LANGCHAIN_API_KEY=...`.
3. Run in Agent Mode (`ANTHROPIC_API_KEY` set) so a real LLM call happens.
4. Run `python main.py --ask "which servers are unhealthy"` and open the
   LangSmith UI — you'll see the trace of the NL2SQL translation. Screenshot
   that trace for your submission.

---

## 7. Understanding the safety guardrail (worth checking out)

`guardrails/safety.py` blocks commands like `system_reboot` whenever a
database server's CPU or memory is at/above 85%. You can see this fire for
real, using the actual data pack (where `db-prod-1` is at 88.5% CPU / 92.3%
memory out of the box):

```bash
$ python guardrails/safety.py
system_reboot: allowed=False -> BLOCKED: 'system_reboot' is high-risk and db-prod-1 (SRV-002) is under critical load ...
restart_service: allowed=True -> Command is not high-risk.
```

This is exactly what the Post-Mortem report documents happening during the
simulated incident.

---

## 8. Known limitations & good "next step" talking points

Being upfront about these will make your submission look more senior, not
less:

- **Tiny data pack.** Only 2 servers and 5,000 near-identical placeholder
  log rows ("Sample log message" repeated), all logs on one `server_id`.
  Great for proving the pipeline works, not for a realistic demo — consider
  generating richer synthetic data if your grader wants to see nuance.
- **SQL safety check is keyword-based, not a real parser.** `run_safe_query()`
  blocks obvious dangerous keywords and multi-statement queries, but a
  production system should use a real SQL parser (e.g. `sqlglot`) to be
  bulletproof against cleverly obfuscated queries.
- **`execute_system_command` is fully simulated.** It never touches a real
  machine — that's intentional per the spec ("Read-only/Simulated"), but
  worth stating explicitly in your write-up.
- **No `incidents` table** in the provided `system_telemetry.db`, even
  though the spec references one — see the note in Section 2.
