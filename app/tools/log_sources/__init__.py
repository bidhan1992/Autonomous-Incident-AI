"""Log source factory — returns the configured source with file fallback.

Priority:
  1. Source named in LOG_SOURCE env var (cloudwatch | datadog | opensearch_logs | splunk | newrelic)
  2. FileLogSource fallback (when source unavailable and LOG_SOURCE_FALLBACK=true, default)
"""
import logging
from typing import Optional

from app.config.settings import get_settings
from app.tools.log_sources.base import BaseLogSource
from app.tools.log_sources.file_store import FileLogSource

logger = logging.getLogger(__name__)

_source_cache: Optional[BaseLogSource] = None


def get_log_source() -> BaseLogSource:
    """Return the active log source singleton."""
    global _source_cache
    if _source_cache is not None:
        return _source_cache

    settings = get_settings()
    name = settings.log_source.lower()

    if name != "file":
        source = _build_source(name)
        if source is not None and source.is_available():
            logger.info("Log source: %s", name)
            _source_cache = source
            return _source_cache

        if settings.log_source_fallback_to_file:
            logger.warning("Log source '%s' unavailable — falling back to file store", name)
        else:
            raise RuntimeError(
                f"Log source '{name}' is not available and LOG_SOURCE_FALLBACK=false"
            )

    _source_cache = FileLogSource()
    logger.info("Log source: file (local JSONL)")
    return _source_cache


def reset_log_source() -> None:
    """Force fresh source selection on next call — used in tests."""
    global _source_cache
    _source_cache = None


def _build_source(name: str) -> Optional[BaseLogSource]:
    try:
        if name == "cloudwatch":
            from app.tools.log_sources.cloudwatch import CloudWatchLogSource
            return CloudWatchLogSource()
        if name == "datadog":
            from app.tools.log_sources.datadog import DatadogLogSource
            return DatadogLogSource()
        if name == "opensearch_logs":
            from app.tools.log_sources.opensearch_logs import OpenSearchLogSource
            return OpenSearchLogSource()
        if name == "splunk":
            from app.tools.log_sources.splunk import SplunkLogSource
            return SplunkLogSource()
        if name == "newrelic":
            from app.tools.log_sources.newrelic import NewRelicLogSource
            return NewRelicLogSource()
    except Exception as exc:
        logger.warning("Failed to initialise log source '%s': %s", name, exc)
    return None
