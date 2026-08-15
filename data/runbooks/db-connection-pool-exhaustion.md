# DB Connection Pool Exhaustion Runbook

## Overview
This runbook covers incidents where a service's database connection pool becomes
exhausted, causing all database-backed requests to fail with timeout errors.

## Symptoms
- HTTP 5xx error rate spike (typically sudden, within minutes)
- Log messages containing:
  - `HikariPool - Connection is not available, request timed out`
  - `Unable to acquire JDBC Connection`
  - `PoolTimeoutException`
  - `DataAccessResourceFailureException`
- High response latency (requests queued waiting for a connection)
- Health check failures if health check requires DB access
- Pool utilisation metrics at 100%

## Common Root Causes

### 1. Pool Size Reduced in Deployment
A recent deployment changed `maximum-pool-size` or `maximum-connections` to a
value lower than required for production concurrency.

**Check**: Review recent deployments for configuration changes.
**Fix**: Roll back the deployment or increase pool size.

### 2. Connection Leak
Application code acquires connections but fails to release them (missing close,
missing finally block, or exception handling gap).

**Check**: Observe pool size growing over time; active connections never return to idle.
**Fix**: Deploy hotfix to close connections properly. Restart service as interim relief.

### 3. Long-Running Queries Holding Connections
Slow or locked queries hold connections for extended periods, starving other requests.

**Check**: Query `pg_stat_activity` or CloudWatch Slow Query Logs.
**Fix**: Kill long-running queries. Optimize slow queries.

### 4. Database Server Overloaded
Database server CPU/memory is saturated, slowing all queries and causing connections to block.

**Check**: Database CloudWatch metrics — CPUUtilization, DatabaseConnections, FreeableMemory.
**Fix**: Scale database vertically or add read replica.

## Diagnosis Steps

1. **Check logs** — search for `HikariPool` or `PoolTimeout` in the last 30 minutes.
2. **Check error summary** — determine when errors started. Compare to deployment history.
3. **Check deployments** — was there a deployment in the 30 minutes before errors started?
4. **Inspect deployment diff** — look for `hikari`, `pool-size`, `max-connections`, or datasource changes.
5. **Check metrics** — is error rate correlated with deployment time?
6. **Check database metrics** — is the database itself healthy?

## Remediation

### If caused by deployment config change
```
Action: rollback_deployment
Risk: MEDIUM
Params: deployment_id of the offending deployment
```
Expected recovery: Error rate should drop below 1% within 90 seconds of rollback.

### If caused by connection leak
```
Action: restart_service (interim)
Risk: LOW
```
Then deploy hotfix to fix the leak.

### If caused by database overload
Escalate to DBA team. Consider scaling the database instance.

## Escalation
- **15 minutes unresolved**: Page the on-call DBA.
- **Database unreachable**: Engage cloud infrastructure team.
- **Multiple services affected**: Declare major incident, page engineering manager.

## Verification
After remediation, check:
- Error rate < 1%
- p99 latency back to baseline (< 500ms)
- HikariPool log shows connections releasing normally
- Health check endpoint returns 200
