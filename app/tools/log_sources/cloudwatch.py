"""AWS CloudWatch Logs source.

Real API docs: https://boto3.amazonaws.com/v1/documentation/api/latest/reference/services/logs.html

Required env vars:
  LOG_SOURCE=cloudwatch
  CLOUDWATCH_REGION=us-east-1
  CLOUDWATCH_LOG_GROUP_PREFIX=/aws/ecs   (service name is appended: /aws/ecs/course-catalog)

AWS credentials are resolved by boto3 in the standard order:
  env vars → ~/.aws/credentials → IAM instance role
"""
import logging
from typing import Optional

from app.config.settings import get_settings
from app.tools.log_sources.base import BaseLogSource, parse_dt

logger = logging.getLogger(__name__)


class CloudWatchLogSource(BaseLogSource):
    source_name = "cloudwatch"

    def is_available(self) -> bool:
        try:
            import boto3  # noqa: F401
            return True
        except ImportError:
            logger.warning("boto3 not installed — pip install boto3")
            return False

    def _client(self):
        import boto3
        return boto3.client("logs", region_name=get_settings().cloudwatch_region)

    def search(
        self,
        service: str,
        start_time: str,
        end_time: str,
        query: Optional[str] = None,
        level: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict]:
        settings = get_settings()
        log_group = f"{settings.cloudwatch_log_group_prefix}/{service}"
        start_ms = int(parse_dt(start_time).timestamp() * 1000)
        end_ms = int(parse_dt(end_time).timestamp() * 1000)

        # Build CloudWatch filter pattern — basic keyword match
        filter_pattern = ""
        if query:
            filter_pattern = f'"{query}"'
        if level:
            filter_pattern += f' "{level}"' if filter_pattern else f'"{level}"'

        client = self._client()
        kwargs = {
            "logGroupName": log_group,
            "startTime": start_ms,
            "endTime": end_ms,
            "limit": limit,
        }
        if filter_pattern:
            kwargs["filterPattern"] = filter_pattern

        try:
            response = client.filter_log_events(**kwargs)
        except client.exceptions.ResourceNotFoundException:
            logger.warning("CloudWatch log group not found: %s", log_group)
            return []

        results = []
        for event in response.get("events", []):
            import json as _json
            try:
                entry = _json.loads(event["message"])
            except (_json.JSONDecodeError, TypeError):
                # Non-JSON log line — wrap it
                entry = {
                    "timestamp": event.get("timestamp", ""),
                    "message": event.get("message", ""),
                    "level": "INFO",
                }
            entry["service"] = service
            results.append(self._normalise(entry))

        return results
