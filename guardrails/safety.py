"""
guardrails/safety.py
--------------------
Beginner note: This is the "Production Resilience -> Safety Guardrails"
requirement. It sits in front of execute_system_command() and blocks
high-risk commands (like a reboot) whenever the database is under
critical load, because rebooting a server that's already struggling can
turn a slow-down into a full outage.

The rule is intentionally simple and readable:
  1. Is the requested command on the HIGH_RISK_COMMANDS list?
  2. If yes, check the CURRENT load of the database server(s).
  3. If any db server's CPU or memory is above the critical threshold,
     BLOCK the command and explain why.
  4. Otherwise, allow it.
"""

from dataclasses import dataclass

from db.db_connector import get_current_db_load

HIGH_RISK_COMMANDS = {
    "system_reboot",
    "force_restart",
    "kill_all_connections",
}

CRITICAL_CPU_THRESHOLD = 85.0
CRITICAL_MEMORY_THRESHOLD = 85.0


@dataclass
class GuardrailResult:
    allowed: bool
    reason: str


def check_command(command: str) -> GuardrailResult:
    """
    Returns GuardrailResult(allowed=False, reason=...) if the command should
    be blocked, otherwise allowed=True.
    """
    if command not in HIGH_RISK_COMMANDS:
        return GuardrailResult(allowed=True, reason="Command is not high-risk.")

    load = get_current_db_load()
    for server in load["db_servers"]:
        cpu = server["cpu_usage_percent"]
        mem = server["memory_usage_percent"]
        if cpu >= CRITICAL_CPU_THRESHOLD or mem >= CRITICAL_MEMORY_THRESHOLD:
            return GuardrailResult(
                allowed=False,
                reason=(
                    f"BLOCKED: '{command}' is high-risk and "
                    f"{server['hostname']} ({server['server_id']}) is under "
                    f"critical load (CPU={cpu}%, MEM={mem}%). Rebooting now "
                    f"risks a longer outage. Wait for load to drop or fail "
                    f"over to a replica first."
                ),
            )

    return GuardrailResult(
        allowed=True,
        reason=f"'{command}' is high-risk but no database server is currently "
               f"under critical load, so it is permitted.",
    )


if __name__ == "__main__":
    for cmd in ["system_reboot", "restart_service", "kill_all_connections"]:
        result = check_command(cmd)
        print(f"{cmd}: allowed={result.allowed} -> {result.reason}")
