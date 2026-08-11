# Playbook: Auth-Service Elevated ERROR Rate

## Symptoms
- A spike in `log_level = 'ERROR'` rows where `service_name = 'Auth-Service'`.
- Often co-occurs with elevated CPU/memory on the database server that
  Auth-Service depends on, because failed auth calls tend to retry
  aggressively.

## Likely Root Causes
1. Downstream database is slow or at capacity (see the
   `playbook_high_cpu_memory.md` playbook) and auth calls are timing out.
2. A bad token/certificate rotation causing authentication failures.
3. A recent deploy introduced a regression in the auth code path.

## Standard Diagnostic Steps
1. Query the `logs` table filtered to `service_name = 'Auth-Service'` and
   `log_level = 'ERROR'`, ordered by `timestamp` descending.
2. Cross-reference the timestamps against the `servers` table's current
   CPU/memory to see if this is a symptom of the database being overloaded
   rather than an Auth-Service problem in isolation.
3. Check if errors are isolated to one `server_id` or spread across the
   fleet (isolated = likely infra issue on that box; spread = likely a
   code/deploy issue).

## Recommended Remediation
1. **Low risk:** Increase the auth service's request timeout / retry
   backoff so it stops hammering an already-slow database.
2. **Low risk:** Roll back the most recent Auth-Service deploy if the
   timing lines up.
3. **High risk:** Rebooting the underlying server — same caution as the
   CPU/memory playbook applies: never reboot a database server while it is
   under critical load.

## Verification
- ERROR rate for Auth-Service returns to baseline (roughly equal mix with
  INFO/WARN, not dominated by ERROR).
- Downstream database CPU/memory also returns to normal, confirming the
  root cause was addressed rather than just the symptom.
