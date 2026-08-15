"""Log search tools — delegates to the configured log source with file fallback.

Log source is selected via LOG_SOURCE env var:
  file (default) | cloudwatch | datadog | opensearch_logs | splunk | newrelic

If the configured source is unavailable and LOG_SOURCE_FALLBACK=true (default),
the file-based source is used automatically.
"""
import json
from typing import Optional

from langchain_core.tools import tool

from app.tools.log_sources import get_log_source


@tool
def search_logs(
    service: str,
    start_time: str,
    end_time: str,
    query: Optional[str] = None,
    level: Optional[str] = None,
    limit: int = 50,
) -> str:
    """Search application logs for a service within a time range.

    Args:
        service: Service name, e.g. 'course-catalog' or 'authentication'.
        start_time: Range start in ISO8601 format, e.g. '2026-08-14T10:25:00Z'.
        end_time: Range end in ISO8601 format, e.g. '2026-08-14T10:40:00Z'.
        query: Optional keyword to filter log messages (case-insensitive).
        level: Optional log level — ERROR, WARN, or INFO.
        limit: Maximum number of entries to return (default 50).

    Returns:
        JSON array of log entries. Each entry has: timestamp, service, level,
        message, and a 'source' field indicating which backend was queried.
    """
    source = get_log_source()
    entries = source.search(service, start_time, end_time, query, level, limit)
    return json.dumps(entries, default=str)


@tool
def get_error_summary(service: str, start_time: str, end_time: str) -> str:
    """Get a statistical error summary for a service over a time window.

    Args:
        service: Service name.
        start_time: Window start in ISO8601 format.
        end_time: Window end in ISO8601 format.

    Returns:
        JSON object with: total_errors, error_rate_pct, dominant_error,
        error_breakdown (message -> count), first_error_at, last_error_at.
    """
    source = get_log_source()
    all_entries = source.search(service, start_time, end_time)
    errors = [e for e in all_entries if e.get("level") == "ERROR"]

    breakdown: dict[str, int] = {}
    for e in errors:
        msg = e.get("message", "unknown")[:120]
        breakdown[msg] = breakdown.get(msg, 0) + 1

    dominant = max(breakdown, key=breakdown.get) if breakdown else ""
    total = len(all_entries)
    error_count = len(errors)

    summary = {
        "service": service,
        "log_source": source.source_name,
        "window_start": start_time,
        "window_end": end_time,
        "total_log_lines": total,
        "total_errors": error_count,
        "error_rate_pct": round(error_count / total * 100, 2) if total else 0.0,
        "dominant_error": dominant,
        "error_breakdown": dict(
            sorted(breakdown.items(), key=lambda x: x[1], reverse=True)[:10]
        ),
        "first_error_at": errors[0]["timestamp"] if errors else None,
        "last_error_at": errors[-1]["timestamp"] if errors else None,
    }
    return json.dumps(summary, default=str)
