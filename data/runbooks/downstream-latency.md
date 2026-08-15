# Downstream Service Latency Runbook

## Overview
This runbook covers cascading latency — when a downstream (upstream-called) service
becomes slow, causing the calling service to queue requests, exhaust thread pools,
and ultimately return 5xx errors.

## Symptoms
- Calling service p99 latency spikes significantly
- Logs show `timeout`, `connection refused`, or `circuit breaker open` for downstream calls
- Downstream service shows independent latency increase
- No deployment to the calling service correlates with the incident

## Common Root Causes

### 1. Downstream Database Issues
The downstream service is slow due to its own database problems (slow queries, locks, pool exhaustion).

### 2. Downstream Deployment
A recent deployment to the downstream service introduced a performance regression.

### 3. Network Congestion
Network latency between services increased (unusual but possible in multi-AZ setups).

### 4. Cascading Load
High traffic to the calling service creates disproportionate load on downstream.

## Diagnosis Steps
1. Check calling service logs for timeout errors and which downstream is affected.
2. Check downstream service logs for its own errors.
3. Check downstream service metrics (latency, error rate).
4. Check service dependency graph to confirm the relationship.
5. Check if the downstream service had a recent deployment.

## Remediation
Depends on root cause of the downstream service's own issue.
Follow the appropriate runbook for the downstream service type.

## Interim Mitigation
- If calling service has a circuit breaker: manually open it to stop upstream saturation.
- Reduce downstream call timeout to fail fast and preserve calling service threads.
