# Bad Deployment Rollback Runbook

## Overview
Use this runbook when a deployment is identified as the root cause of a production
incident and rolling back to the previous version is the appropriate remediation.

## When to Roll Back

Roll back a deployment when ALL of the following are true:
1. A deployment occurred within 60 minutes before the incident started.
2. The deployment changed code or configuration relevant to the failing behaviour.
3. The previous version was stable.
4. A hotfix cannot be deployed faster than rolling back.

## Risk Assessment

| Deployment Type | Risk Level |
|---|---|
| Configuration-only change | LOW |
| Application code change | MEDIUM |
| Database schema migration | HIGH (requires DBA approval) |
| Infrastructure change | HIGH |

## Rollback Procedure (Simulated)

```
Action: rollback_deployment
Params: {"deployment_id": "<deployment_id_to_rollback>"}
```

In production this triggers:
1. CI/CD pipeline re-deploys the previous tagged version.
2. Health checks confirm new pods are ready.
3. Traffic shifts to rolled-back version.
4. Old pods are terminated.

## Verification After Rollback
- Error rate should drop within 90 seconds.
- Check health endpoint returns 200.
- Confirm version in `/actuator/info` matches expected previous version.
- Monitor for 10 minutes to ensure stability.

## Post-Rollback Actions
1. Create a post-mortem issue.
2. Identify why staging did not catch the issue.
3. Fix the root cause before re-deploying.
4. Add a regression test.
