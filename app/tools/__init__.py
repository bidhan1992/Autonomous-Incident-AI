from app.tools.logs import search_logs, get_error_summary
from app.tools.deployments import get_recent_deployments, get_deployment
from app.tools.knowledge import search_runbooks, search_previous_incidents, get_service_dependencies
from app.tools.metrics import get_service_metrics, get_service_health
from app.tools.remediation import (
    simulate_rollback_deployment,
    simulate_restart_service,
    simulate_disable_feature_flag,
)

# All tools available to the supervisor agent in Phase 1
ALL_TOOLS = [
    search_logs,
    get_error_summary,
    get_recent_deployments,
    get_deployment,
    search_runbooks,
    search_previous_incidents,
    get_service_dependencies,
    get_service_metrics,
    get_service_health,
    simulate_rollback_deployment,
    simulate_restart_service,
    simulate_disable_feature_flag,
]

TOOL_REGISTRY: dict = {t.name: t for t in ALL_TOOLS}


def get_all_tools() -> list:
    return ALL_TOOLS
