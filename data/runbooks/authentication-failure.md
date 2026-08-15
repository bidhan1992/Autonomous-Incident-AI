# Authentication Service Failure Runbook

## Overview
This runbook covers incidents where the authentication service is unavailable or
returning errors, preventing users from logging in or causing session validation
failures across dependent services.

## Impact
Authentication failure is typically a P1 incident — it blocks all users from
accessing any service that requires authentication.

## Symptoms
- POST /auth/token returning 5xx
- JWT validation failing across all services
- Session token not found errors
- Spike in 401/403 errors across the platform

## Common Root Causes

### 1. Redis Cache Failure (Sessions)
See the Redis Failure runbook. Auth service depends on Redis for session storage.

### 2. Database Connectivity Issues
Auth service cannot reach its user database.

### 3. JWT Secret Rotation
A JWT signing key was rotated without proper grace period for existing tokens.

### 4. Downstream Identity Provider (IdP) Failure
SAML/OAuth IdP is unreachable.

## Diagnosis Steps
1. Check auth service logs for the dominant error type.
2. Check if Redis is reachable (session storage).
3. Check if auth DB is reachable.
4. Check if a deployment occurred in the last 30 minutes.
5. Check IdP health status page if applicable.

## Remediation

### If Redis failure:
Follow Redis Failure runbook.

### If DB connectivity:
Follow DB Connection Pool Exhaustion runbook.

### If deployment regression:
Follow Bad Deployment Rollback runbook.

## Escalation
Authentication failure is always a P1 — page the on-call immediately.
