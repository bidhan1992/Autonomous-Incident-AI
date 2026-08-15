"""GitHub Deployments API source — tracks environment deployments per repo.

Real API docs: https://docs.github.com/en/rest/deployments/deployments

Required env vars:
  DEPLOYMENT_SOURCE=github_actions
  GITHUB_TOKEN=ghp_...          (read:deployments scope)
  GITHUB_ORG=your-org
  GITHUB_REPOS=course-catalog,enrollment,...
  GITHUB_ENVIRONMENT=production  (default: production)
"""
import json
import logging
import urllib.request
from typing import Optional

from app.config.settings import get_settings
from app.tools.deployment_sources.base import BaseDeploymentSource, parse_dt

logger = logging.getLogger(__name__)

_GH_API = "https://api.github.com"


class GitHubActionsSource(BaseDeploymentSource):
    source_name = "github_actions"

    def is_available(self) -> bool:
        return bool(get_settings().github_token)

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {get_settings().github_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _get(self, url: str) -> dict | list:
        req = urllib.request.Request(url, headers=self._headers())
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())

    def list_deployments(self, service: str, start_time: str, end_time: str) -> list[dict]:
        settings = get_settings()
        org = settings.github_org
        env = settings.github_environment
        start_dt = parse_dt(start_time)
        end_dt = parse_dt(end_time)

        url = f"{_GH_API}/repos/{org}/{service}/deployments?environment={env}&per_page=25"
        try:
            deployments = self._get(url)
        except Exception as exc:
            logger.warning("GitHub deployments API failed for %s: %s", service, exc)
            return []

        results = []
        for dep in deployments:
            created = parse_dt(dep.get("created_at", "1970-01-01T00:00:00Z"))
            if not (start_dt <= created <= end_dt):
                continue
            # Fetch deployment status
            status = self._get_status(org, service, dep["id"])
            results.append(self._tag({
                "deployment_id": f"GH-DEP-{dep['id']}",
                "service": service,
                "deployed_at": dep.get("created_at", ""),
                "deployed_by": dep.get("creator", {}).get("login", "unknown"),
                "version": dep.get("ref", ""),
                "previous_version": "",
                "status": status,
                "changes_summary": dep.get("description", ""),
                "changed_files": [],
                "config_changes": {},
                "rollback_available": True,
                "commit_id": dep.get("sha", ""),
                "environment": dep.get("environment", "production"),
                "github_deployment_id": dep["id"],
            }))

        return sorted(results, key=lambda d: d["deployed_at"], reverse=True)

    def _get_status(self, org: str, service: str, dep_id: int) -> str:
        try:
            statuses = self._get(
                f"{_GH_API}/repos/{org}/{service}/deployments/{dep_id}/statuses?per_page=1"
            )
            return statuses[0]["state"].capitalize() if statuses else "Unknown"
        except Exception:
            return "Unknown"

    def get_deployment(self, deployment_id: str) -> Optional[dict]:
        """Fetch a single GitHub deployment by its GH-DEP-{id} identifier."""
        settings = get_settings()
        org = settings.github_org
        # deployment_id format: "GH-DEP-{github_id}-{service}" or just the numeric part
        try:
            # Try extracting the numeric ID
            gh_id = deployment_id.replace("GH-DEP-", "").split("-")[0]
            # We need the service name — stored in the deployment record itself
            # Try all repos configured
            for repo in settings.github_repos.split(","):
                repo = repo.strip()
                if not repo:
                    continue
                try:
                    dep = self._get(f"{_GH_API}/repos/{org}/{repo}/deployments/{gh_id}")
                    if isinstance(dep, dict) and "id" in dep:
                        status = self._get_status(org, repo, dep["id"])
                        return self._tag({
                            "deployment_id": deployment_id,
                            "service": repo,
                            "deployed_at": dep.get("created_at", ""),
                            "deployed_by": dep.get("creator", {}).get("login", "unknown"),
                            "version": dep.get("ref", ""),
                            "status": status,
                            "changes_summary": dep.get("description", ""),
                            "changed_files": [],
                            "config_changes": {},
                            "rollback_available": True,
                            "commit_id": dep.get("sha", ""),
                        })
                except Exception:
                    continue
        except Exception as exc:
            logger.warning("GitHub get_deployment(%s) failed: %s", deployment_id, exc)
        return None
