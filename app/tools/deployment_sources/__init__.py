"""Deployment source factory — returns configured source with file fallback."""
import logging
from typing import Optional

from app.config.settings import get_settings
from app.tools.deployment_sources.base import BaseDeploymentSource
from app.tools.deployment_sources.file_store import FileDeploymentSource

logger = logging.getLogger(__name__)

_source_cache: Optional[BaseDeploymentSource] = None


def get_deployment_source() -> BaseDeploymentSource:
    """Return the active deployment source singleton."""
    global _source_cache
    if _source_cache is not None:
        return _source_cache

    settings = get_settings()
    name = settings.deployment_source.lower()

    if name != "file":
        source = _build_source(name)
        if source is not None and source.is_available():
            logger.info("Deployment source: %s", name)
            _source_cache = source
            return _source_cache

        if settings.deployment_source_fallback_to_file:
            logger.warning(
                "Deployment source '%s' unavailable — falling back to file store", name
            )
        else:
            raise RuntimeError(
                f"Deployment source '{name}' not available and DEPLOYMENT_SOURCE_FALLBACK=false"
            )

    _source_cache = FileDeploymentSource()
    logger.info("Deployment source: file (local JSON)")
    return _source_cache


def reset_deployment_source() -> None:
    """Force fresh source selection on next call — used in tests."""
    global _source_cache
    _source_cache = None


def _build_source(name: str) -> Optional[BaseDeploymentSource]:
    try:
        if name == "codedeploy":
            from app.tools.deployment_sources.codedeploy import CodeDeploySource
            return CodeDeploySource()
        if name == "github_actions":
            from app.tools.deployment_sources.github_actions import GitHubActionsSource
            return GitHubActionsSource()
        if name == "github_releases":
            from app.tools.deployment_sources.github_releases import GitHubReleasesSource
            return GitHubReleasesSource()
    except Exception as exc:
        logger.warning("Failed to initialise deployment source '%s': %s", name, exc)
    return None
