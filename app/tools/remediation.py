"""Simulated remediation tools — all actions are safe no-ops in Phase 1.

SECURITY CONTRACT
-----------------
The LLM selects a structured action object.
These tool functions execute the action deterministically.
No shell commands, no direct infrastructure access.
All actions are simulated and logged.
"""
import json
from datetime import datetime

from langchain_core.tools import tool


@tool
def simulate_rollback_deployment(deployment_id: str) -> str:
    """[SIMULATED] Roll back a deployment to its previous version.

    This is a SIMULATED action — no real infrastructure is modified.
    Requires prior human approval for MEDIUM or HIGH risk deployments.

    Args:
        deployment_id: The deployment to roll back, e.g. 'DEP-5482'.

    Returns:
        JSON object with: success, deployment_id, action, message, executed_at.
    """
    result = {
        "success": True,
        "deployment_id": deployment_id,
        "action": "rollback_deployment",
        "simulated": True,
        "message": (
            f"[SIMULATED] Deployment {deployment_id} rolled back successfully. "
            "Previous stable version restored. Traffic is being shifted."
        ),
        "executed_at": datetime.utcnow().isoformat() + "Z",
    }
    return json.dumps(result)


@tool
def simulate_restart_service(service: str) -> str:
    """[SIMULATED] Gracefully restart a service to clear runtime state.

    This is a SIMULATED action — no real infrastructure is modified.

    Args:
        service: Service name to restart, e.g. 'course-catalog'.

    Returns:
        JSON object with: success, service, action, message, executed_at.
    """
    result = {
        "success": True,
        "service": service,
        "action": "restart_service",
        "simulated": True,
        "message": (
            f"[SIMULATED] Service '{service}' restarted successfully. "
            "All pods are healthy. Connection pools re-initialised."
        ),
        "executed_at": datetime.utcnow().isoformat() + "Z",
    }
    return json.dumps(result)


@tool
def simulate_disable_feature_flag(feature_flag: str) -> str:
    """[SIMULATED] Disable a feature flag to revert a behaviour change.

    This is a SIMULATED action — no real feature flag store is modified.

    Args:
        feature_flag: Feature flag key to disable, e.g. 'enable_pdf_v2'.

    Returns:
        JSON object with: success, feature_flag, action, message, executed_at.
    """
    result = {
        "success": True,
        "feature_flag": feature_flag,
        "action": "disable_feature_flag",
        "simulated": True,
        "message": (
            f"[SIMULATED] Feature flag '{feature_flag}' disabled. "
            "All traffic now uses the previous code path."
        ),
        "executed_at": datetime.utcnow().isoformat() + "Z",
    }
    return json.dumps(result)
