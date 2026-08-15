# Cache Invalidation Failure Runbook## OverviewThis runbook covers incidents where cached data becomes stale or incorrect, causing users to see outdated information or incorrect responses despite data being updated in the database.
## Symptoms- Users report seeing outdated data after writes- Inconsistency between API responses for different users- Cache hit rate unusually high (>99%) during an incident- Database shows correct data but API returns stale data## Common Root Causes**1. Cache key collision (multi-tenant)**
Cache key does not include tenant ID, causing cross-tenant data leakage.
**2. Missing cache invalidation on write**
Write path does not call cache.delete() or cache.invalidate().
**3. Race condition between write and invalidation**
Cache re-populated with stale data between write and invalidation.
**4. Incorrect TTL**
TTL set too high — data stays cached long after it changes.
## Diagnosis Steps1. Reproduce the issue — fetch data via API (should show stale) vs directly from database (should show fresh).
2. Check Redis for the cache key: redis-cli GET {cache_key}.
3. Verify cache key format includes all discriminating fields (user_id, tenant_id, resource_id).
4. Check write path code for cache.delete() calls.
## Remediation**Immediate (all cases):** Flush affected cache namespace.
redis-cli --scan --pattern 'course:*' | xargs redis-cli del**If key collision:** Fix key generation to include missing discriminating field. Re-deploy.
**If missing invalidation:** Add cache.delete(key) to write path. Re-deploy.
## VerificationVerify stale data is no longer returned. Confirm cache miss rate increases briefly then stabilises. Monitor database load during cache warm-up.