"""New Relic log source via NerdGraph (GraphQL) API.

Real API docs: https://docs.newrelic.com/docs/apis/nerdgraph/examples/nerdgraph-nrql-tutorial/

Required env vars:
  LOG_SOURCE=newrelic
  NEWRELIC_API_KEY=NRAK-...
  NEWRELIC_ACCOUNT_ID=1234567
  NEWRELIC_REGION=us               (us | eu)
"""
import json
import logging
import urllib.request
from typing import Optional

from app.config.settings import get_settings
from app.tools.log_sources.base import BaseLogSource

logger = logging.getLogger(__name__)


class NewRelicLogSource(BaseLogSource):
    source_name = "newrelic"

    def is_available(self) -> bool:
        s = get_settings()
        return bool(s.newrelic_api_key and s.newrelic_account_id)

    def _endpoint(self) -> str:
        region = get_settings().newrelic_region
        return (
            "https://api.eu.newrelic.com/graphql"
            if region == "eu"
            else "https://api.newrelic.com/graphql"
        )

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

        # Build NRQL query
        where_clauses = [f"service = '{service}'"]
        if level:
            where_clauses.append(f"level = '{level.upper()}'")
        if query:
            where_clauses.append(f"message LIKE '%{query}%'")

        where = " AND ".join(where_clauses)
        nrql = (
            f"SELECT timestamp, level, message, hostname FROM Log "
            f"WHERE {where} "
            f"SINCE '{start_time}' UNTIL '{end_time}' "
            f"LIMIT {limit}"
        )

        gql = json.dumps({
            "query": """
            {
              actor {
                account(id: %s) {
                  nrql(query: "%s") {
                    results
                  }
                }
              }
            }
            """ % (settings.newrelic_account_id, nrql.replace('"', '\\"'))
        }).encode()

        req = urllib.request.Request(
            self._endpoint(),
            data=gql,
            headers={
                "Api-Key": settings.newrelic_api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
        except Exception as exc:
            logger.warning("New Relic query failed: %s", exc)
            return []

        rows = (
            data.get("data", {})
            .get("actor", {})
            .get("account", {})
            .get("nrql", {})
            .get("results", [])
        )

        results = []
        for row in rows:
            results.append(self._normalise({
                "timestamp": row.get("timestamp", ""),
                "service": service,
                "level": row.get("level", "INFO"),
                "message": row.get("message", ""),
                "host": row.get("hostname", ""),
            }))

        return results
