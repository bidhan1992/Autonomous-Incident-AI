"""
sync_knowledge_base.py — pull from all configured knowledge sources and
write normalised data to data/incidents/ and data/runbooks/.

After running this, run index_documents.py to embed the new content into
OpenSearch for hybrid retrieval.

Usage:
    python scripts/sync_knowledge_base.py

Credentials (all optional — falls back to simulated data if not set):
    PAGERDUTY_API_KEY
    GITHUB_TOKEN + GITHUB_ORG + GITHUB_REPOS
    JIRA_API_TOKEN + JIRA_BASE_URL + JIRA_EMAIL + JIRA_PROJECT
    CONFLUENCE_API_TOKEN + CONFLUENCE_BASE_URL + CONFLUENCE_EMAIL + CONFLUENCE_SPACE
"""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
logger = logging.getLogger(__name__)

from app.config.settings import get_settings
from scripts.connectors.confluence import ConfluenceConnector
from scripts.connectors.github_issues import GitHubIssuesConnector
from scripts.connectors.jira import JiraConnector
from scripts.connectors.pagerduty import PagerDutyConnector


def main() -> int:
    settings = get_settings()
    data_path = Path(settings.data_path)

    connectors = [
        PagerDutyConnector(data_path),
        GitHubIssuesConnector(data_path),
        JiraConnector(data_path),
        ConfluenceConnector(data_path),
    ]

    total_incidents = total_runbooks = 0
    print(f"\nSyncing knowledge base from {len(connectors)} sources...\n")

    for connector in connectors:
        try:
            result = connector.sync()
            print(
                f"  [{result['source']:20s}]  "
                f"fetched={result['records_fetched']:3d}  "
                f"incidents={result['incidents_written']:3d}  "
                f"runbooks={result['runbooks_written']:3d}"
            )
            total_incidents += result["incidents_written"]
            total_runbooks += result["runbooks_written"]
        except Exception as exc:
            logger.error("Connector %s failed: %s", connector.source_system, exc)

    print(f"\nTotal written: {total_incidents} incident(s), {total_runbooks} runbook(s)")
    print("\nNext step: python scripts/index_documents.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
