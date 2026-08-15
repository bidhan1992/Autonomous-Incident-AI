"""GitHub Releases as deployment records — maps tagged releases to deployments.

Real API docs: https://docs.github.com/en/rest/releases/releases

Required env vars:
  DEPLOYMENT_SOURCE=github_releases
  GITHUB_TOKEN=ghp_...
  GITHUB_ORG=your-org
  GITHUB_REPOS=course-catalog,enrollment,...
"""
import json
import logging
import urllib.request
from typing import Optional

from app.config.settings import get_settings
from app.tools.deployment_sources.base import BaseDeploymentSource, parse_dt

logger = logging.getLogger(__name__)

_GH_API = "https://api.github.com"


class GitHubReleasesSource(BaseDeploymentSource):
    source_name = "github_releases"

    def is_available(self) -> bool:
        return bool(get_settings().github_token)

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {get_settings().github_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _get(self, url: str):
        req = urllib.request.Request(url, headers=self._headers())
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())

    def list_deployments(self, service: str, start_time: str, end_time: str) -> list[dict]:
        settings = get_settings()
        org = settings.github_org
        start_dt = parse_dt(start_time)
        end_dt = parse_dt(end_time)

        try:
            releases = self._get(f"{_GH_API}/repos/{org}/{service}/releases?per_page=25")
        except Exception as exc:
            logger.warning("GitHub Releases API failed for %s: %s", service, exc)
            return []

        results = []
        for rel in releases:
            published = parse_dt(rel.get("published_at") or rel.get("created_at", "1970-01-01T00:00:00Z"))
            if not (start_dt <= published <= end_dt):
                continue
            results.append(self._normalise(rel, service))

        return sorted(results, key=lambda d: d["deployed_at"], reverse=True)

    def get_deployment(self, deployment_id: str) -> Optional[dict]:
        settings = get_settings()
        org = settings.github_org
        # deployment_id format: "GH-REL-{release_id}-{service}"
        try:
            parts = deployment_id.replace("GH-REL-", "").split("-", 1)
            rel_id = parts[0]
            service = parts[1] if len(parts) > 1 else ""
            if not service:
                for repo in settings.github_repos.split(","):
                    repo = repo.strip()
                    try:
                        rel = self._get(f"{_GH_API}/repos/{org}/{repo}/releases/{rel_id}")
                        if "id" in rel:
                            return self._normalise(rel, repo)
                    except Exception:
                        continue
            else:
                rel = self._get(f"{_GH_API}/repos/{org}/{service}/releases/{rel_id}")
                return self._normalise(rel, service)
        except Exception as exc:
            logger.warning("GitHub get_deployment(%s) failed: %s", deployment_id, exc)
        return None

    def _normalise(self, rel: dict, service: str) -> dict:
        published = rel.get("published_at") or rel.get("created_at", "")
        return self._tag({
            "deployment_id": f"GH-REL-{rel['id']}-{service}",
            "service": service,
            "deployed_at": published,
            "deployed_by": rel.get("author", {}).get("login", "unknown"),
            "version": rel.get("tag_name", ""),
            "previous_version": "",
            "status": "Succeeded",
            "changes_summary": rel.get("name", "") + ": " + (rel.get("body", "")[:200] or ""),
            "changed_files": [],
            "config_changes": {},
            "rollback_available": True,
            "commit_id": rel.get("target_commitish", ""),
            "release_url": rel.get("html_url", ""),
            "is_prerelease": rel.get("prerelease", False),
        })
