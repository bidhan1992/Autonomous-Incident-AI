# Redis / Cache Failure Runbook

## Overview
This runbook covers incidents where Redis cache failure or eviction causes
service degradation, typically affecting authentication sessions, rate limiting,
or frequently-accessed data.

## Symptoms
- Authentication failures (`Could not connect to Redis`)
- Session invalidation errors
- Sudden increase in database load (cache bypass)
- Redis `ERRORSTATS` showing connection errors
- Metrics: high eviction rate, memory near `maxmemory`

## Common Root Causes

### 1. Redis Memory Exhaustion + Eviction
Redis reached `maxmemory` and is evicting keys (including live session tokens).

**Check**: `redis-cli INFO memory` — check `used_memory` vs `maxmemory`.
**Fix**: Purge stale keys, increase `maxmemory`, or scale Redis instance.

### 2. Redis Connection Pool Exhausted
Application connection pool to Redis is exhausted.

**Check**: Application logs for `RedisConnectionException` or `JedisExhaustedException`.
**Fix**: Restart application service to reset connection pool.

### 3. Redis Server Down
Redis instance is unreachable.

**Check**: `redis-cli ping` from application host.
**Fix**: Restart Redis service or fail over to replica.

## Diagnosis Steps
1. Check service logs for Redis-related errors.
2. Check Redis memory metrics.
3. Check Redis eviction rate (`evicted_keys` in INFO stats).
4. Verify Redis is reachable.

## Remediation

### Cache purge (safe — all caches are rebuilt on miss)
```
Action: purge_cache
Risk: LOW
```

### Service restart (clears in-memory connection pool)
```
Action: restart_service
Risk: LOW
```

## Escalation
- **Redis unreachable**: Page infrastructure team immediately.
- **Data loss concern**: Stop writes, page DBA team.
