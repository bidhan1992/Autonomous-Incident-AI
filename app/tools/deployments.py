"""Deployment tools — delegates to the configured deployment source with file fallback.

Deployment source is selected via DEPLOYMENT_SOURCE env var:
  file (default) | codedeploy | github_actions | github_releases | aws_ecs

If the configured source is unavailable and DEPLOYMENT_SOURCE_FALLBACK=true (default),
the file-based source is used automatically.
"""
import json
from typing import Optional

from langchain_core.tools import tool

from app.tools.deployment_sources import get_deployment_source


@tool
def get_recent_deployments(service: str, start_time: str, end_time: str) -> str:
    """Return deployments to a service within a time window, newest first.

    Args:
        service: Service name, e.g. 'course-catalog'.
        start_time: Window start in ISO8601 format.
        end_time: Window end in ISO8601 format.

    Returns:
        JSON array of deployment summaries. Each item has: deployment_id,
        service, deployed_at, deployed_by, version, changes_summary, status,
        and a 'source' field indicating which backend was queried.
    """
    source = get_deployment_source()
    results = source.list_deployments(service, start_time, end_time)
    return json.dumps(results, default=str)


@tool
def get_deployment(deployment_id: str) -> str:
    """Fetch full details for a specific deployment.

    Args:
        deployment_id: Deployment identifier, e.g. 'DEP-5482' (file),
                       'd-ABC123' (CodeDeploy), 'GH-DEP-123' (GitHub).

    Returns:
        JSON object with full deployment metadata including changed_files,
        config_changes, commit_id, and rollback_available.
        Returns an error object if the deployment is not found.
    """
    source = get_deployment_source()
    result = source.get_deployment(deployment_id)
    if result is None:
        return json.dumps({"error": f"Deployment {deployment_id} not found"})
    return json.dumps(result, default=str)
