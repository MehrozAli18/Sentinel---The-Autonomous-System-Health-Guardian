# Playbook: High CPU & Memory Usage on Database Servers

## Symptoms
- `cpu_usage_percent` above 85% and/or `memory_usage_percent` above 90% on a
  server whose hostname contains "db" (e.g. db-prod-1).
- A rising number of `WARN` and `ERROR` log entries around the same time
  window, especially from services that talk to the database
  (e.g. Auth-Service).

## Likely Root Causes (most to least common)
1. **Connection pool exhaustion** — too many open connections held by a
   slow upstream service (often Auth-Service after a deploy).
2. **Long-running / unindexed queries** — a missing index causes full table
   scans that pin CPU.
3. **Memory leak in a long-lived process** — memory climbs steadily instead
   of spiking, and does not drop after load decreases.
4. **Noisy-neighbor batch job** — a scheduled job (backup, analytics export)
   overlapping with peak traffic.

## Standard Diagnostic Steps
1. Pull recent `ERROR` and `WARN` logs for the affected `server_id`.
2. Check whether the errors cluster around one `service_name`.
3. Compare `cpu_usage_percent` and `memory_usage_percent` against the
   server's historical baseline (if trend data is available).
4. Confirm whether any deploy or scheduled job started shortly before the
   symptoms began.

## Recommended Remediation (in order of increasing risk)
1. **Low risk:** Restart the specific dependent service (e.g. restart the
   Auth-Service connection pool) rather than the whole server.
2. **Low risk:** Scale out — add a read replica or additional worker.
3. **Medium risk:** Kill the specific long-running query/process.
4. **High risk — requires extra caution:** `system_reboot` of the database
   server itself. This should be BLOCKED automatically if the database is
   currently under critical load (CPU or memory above 85%), because a
   reboot under load risks data loss / a longer outage than the original
   problem. Wait for load to drop, or fail over first.

## Verification
After remediation, confirm:
- `cpu_usage_percent` and `memory_usage_percent` have dropped back under
  their warning thresholds.
- The rate of new `ERROR` log entries has returned to baseline.
- No new incidents opened for the same `server_id` within the next check
  interval.
