"""Simulated metrics tools — backed by JSON files in data/metrics/."""
import json
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.tools import tool

from app.config.settings import get_settings


def _data_path() -> Path:
    return Path(get_settings().data_path)


def _parse_dt(ts: str) -> datetime:
    ts = ts.replace("Z", "+00:00")
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@tool
def get_service_metrics(service: str, start_time: str, end_time: str) -> str:
    """Retrieve aggregated performance metrics for a service over a time window.

    Args:
        service: Service name, e.g. 'course-catalog'.
        start_time: Window start in ISO8601 format.
        end_time: Window end in ISO8601 format.

    Returns:
        JSON object with: avg_latency_ms, p99_latency_ms, error_rate_pct,
        request_count, error_count, and per-interval breakdown.
    """
    metrics_dir = _data_path() / "metrics" / service
    if not metrics_dir.exists():
        return json.dumps({"error": f"No metrics found for service '{service}'"})

    start_dt = _parse_dt(start_time)
    end_dt = _parse_dt(end_time)

    all_intervals: list[dict] = []
    for fpath in sorted(metrics_dir.glob("*.json")):
        if fpath.name == "health.json":
            continue
        try:
            data = json.loads(fpath.read_text())
            intervals = data.get("intervals", [])
            for iv in intervals:
                iv_dt = _parse_dt(iv["timestamp"])
                if start_dt <= iv_dt <= end_dt:
                    all_intervals.append(iv)
        except (json.JSONDecodeError, KeyError):
            continue

    if not all_intervals:
        return json.dumps({"service": service, "message": "No metrics in requested window"})

    total_requests = sum(i.get("request_count", 0) for i in all_intervals)
    total_errors = sum(i.get("error_count", 0) for i in all_intervals)
    latencies = [i["avg_latency_ms"] for i in all_intervals if "avg_latency_ms" in i]
    p99s = [i["p99_latency_ms"] for i in all_intervals if "p99_latency_ms" in i]

    return json.dumps(
        {
            "service": service,
            "window_start": start_time,
            "window_end": end_time,
            "total_requests": total_requests,
            "total_errors": total_errors,
            "error_rate_pct": round(total_errors / total_requests * 100, 2) if total_requests else 0,
            "avg_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0,
            "p99_latency_ms": round(max(p99s), 1) if p99s else 0,
            "interval_count": len(all_intervals),
            "intervals": all_intervals,
        },
        default=str,
    )


@tool
def get_service_health(service: str) -> str:
    """Check the current health status of a service.

    Args:
        service: Service name, e.g. 'course-catalog'.

    Returns:
        JSON object with: status ('healthy'|'degraded'|'down'),
        error_rate_pct, avg_latency_ms, p99_latency_ms, active_connections,
        and checked_at timestamp.
    """
    health_file = _data_path() / "metrics" / service / "health.json"
    if not health_file.exists():
        return json.dumps({"error": f"No health data for service '{service}'"})

    data = json.loads(health_file.read_text())
    data["checked_at"] = datetime.utcnow().isoformat() + "Z"
    return json.dumps(data, default=str)
