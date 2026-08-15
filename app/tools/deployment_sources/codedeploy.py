"""AWS CodeDeploy deployment source.

Real API docs: https://boto3.amazonaws.com/v1/documentation/api/latest/reference/services/codedeploy.html

Required env vars / AWS setup:
  DEPLOYMENT_SOURCE=codedeploy
  CODEDEPLOY_APPLICATION_PREFIX=incident-ai   (application name = prefix + "-" + service)
  CODEDEPLOY_DEPLOYMENT_GROUP=production
  CODEDEPLOY_REGION=us-east-1

AWS credentials resolved by boto3: env vars → ~/.aws/credentials → IAM instance role.
"""
import logging
from datetime import datetime
from typing import Optional

from app.config.settings import get_settings
from app.tools.deployment_sources.base import BaseDeploymentSource, parse_dt

logger = logging.getLogger(__name__)


class CodeDeploySource(BaseDeploymentSource):
    source_name = "codedeploy"

    def is_available(self) -> bool:
        try:
            import boto3  # noqa: F401
            return True
        except ImportError:
            logger.warning("boto3 not installed — pip install boto3")
            return False

    def _client(self):
        import boto3
        return boto3.client("codedeploy", region_name=get_settings().codedeploy_region)

    def _app_name(self, service: str) -> str:
        prefix = get_settings().codedeploy_application_prefix
        return f"{prefix}-{service}" if prefix else service

    def list_deployments(self, service: str, start_time: str, end_time: str) -> list[dict]:
        client = self._client()
        settings = get_settings()
        start_dt = parse_dt(start_time)
        end_dt = parse_dt(end_time)

        try:
            resp = client.list_deployments(
                applicationName=self._app_name(service),
                deploymentGroupName=settings.codedeploy_deployment_group,
                createTimeRange={"start": start_dt, "end": end_dt},
                includeOnlyStatuses=["Succeeded", "Failed", "Stopped"],
            )
        except Exception as exc:
            logger.warning("CodeDeploy list_deployments failed: %s", exc)
            return []

        deployment_ids = resp.get("deployments", [])
        results = []
        for dep_id in deployment_ids[:20]:  # cap to avoid excess API calls
            detail = self.get_deployment(dep_id)
            if detail:
                results.append(detail)

        return sorted(results, key=lambda d: d.get("deployed_at", ""), reverse=True)

    def get_deployment(self, deployment_id: str) -> Optional[dict]:
        client = self._client()
        try:
            resp = client.get_deployment(deploymentId=deployment_id)
        except Exception as exc:
            logger.warning("CodeDeploy get_deployment(%s) failed: %s", deployment_id, exc)
            return None

        info = resp.get("deploymentInfo", {})
        revision = info.get("revision", {}).get("gitHubLocation", {})
        return self._tag({
            "deployment_id": deployment_id,
            "service": info.get("applicationName", "").removeprefix(
                get_settings().codedeploy_application_prefix + "-"
            ),
            "deployed_at": info.get("createTime", datetime.utcnow()).isoformat()
                           if not isinstance(info.get("createTime"), str)
                           else info["createTime"],
            "deployed_by": info.get("creator", "unknown"),
            "version": revision.get("commitId", "")[:8] or info.get("deploymentId", ""),
            "previous_version": "",
            "status": info.get("status", "Unknown"),
            "changes_summary": info.get("description", ""),
            "changed_files": [],
            "config_changes": {},
            "rollback_available": info.get("rollbackInfo", {}).get("rollbackDeploymentId") is not None,
            "commit_id": revision.get("commitId", ""),
            "repository": revision.get("repository", ""),
        })
