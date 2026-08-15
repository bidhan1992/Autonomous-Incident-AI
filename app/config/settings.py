from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM
    llm_provider: Literal["openai", "azure"] = "openai"
    llm_model: str = "gpt-4o"
    openai_api_key: str = ""

    # Azure OpenAI — only read when llm_provider == "azure"
    azure_openai_api_key: str = ""
    azure_openai_endpoint: str = ""
    azure_openai_deployment: str = ""
    azure_openai_api_version: str = "2024-02-01"

    # Data
    data_path: str = "./data"

    # Database — PostgreSQL for production; leave empty to use in-memory store
    database_url: str = ""   # e.g. postgresql://user:pass@localhost:5432/incident_ai

    # Logging
    log_level: str = "INFO"

    # Webhook intake — secrets for signature verification
    webhook_verify_signatures: bool = True   # set False for local testing
    cloudwatch_webhook_token: str = ""        # URL token: /webhooks/cloudwatch?token=<value>
    pagerduty_webhook_secret: str = ""        # HMAC-SHA256 signing secret
    datadog_webhook_secret: str = ""          # HMAC-SHA256 signing secret
    newrelic_webhook_key: str = ""            # X-NR-WEBHOOK-KEY shared secret
    # JSON dict mapping platform service names to canonical names
    # e.g. '{"course-catalog-api": "course-catalog", "Course Catalog": "course-catalog"}'
    service_name_aliases: str = "{}"

    # Deployment source
    deployment_source: str = "file"   # file | codedeploy | github_actions | github_releases
    deployment_source_fallback_to_file: bool = True

    # AWS CodeDeploy
    codedeploy_application_prefix: str = ""   # prefix + "-" + service = application name
    codedeploy_deployment_group: str = "production"
    codedeploy_region: str = "us-east-1"

    # GitHub (shared with log sources and knowledge connectors)
    github_token: str = ""
    github_org: str = ""
    github_repos: str = ""             # comma-separated: "course-catalog,enrollment"
    github_environment: str = "production"

    # Log source — which backend to query for application logs
    log_source: str = "file"              # file | cloudwatch | datadog | opensearch_logs | splunk | newrelic
    log_source_fallback_to_file: bool = True  # fall back to local files if source unavailable

    # CloudWatch
    cloudwatch_region: str = "us-east-1"
    cloudwatch_log_group_prefix: str = "/aws/ecs"   # service name appended: /aws/ecs/course-catalog

    # Datadog
    datadog_api_key: str = ""
    datadog_app_key: str = ""
    datadog_site: str = "datadoghq.com"

    # OpenSearch (logs index — separate from knowledge base index)
    opensearch_logs_index: str = "service-logs"

    # Splunk
    splunk_host: str = ""
    splunk_port: int = 8089
    splunk_token: str = ""

    # New Relic
    newrelic_api_key: str = ""
    newrelic_account_id: str = ""
    newrelic_region: str = "us"           # us | eu

    # OpenSearch (replaces Qdrant from Phase 2)
    opensearch_host: str = "localhost"
    opensearch_port: int = 9200
    opensearch_username: str = "admin"
    opensearch_password: str = "admin"
    opensearch_use_ssl: bool = False       # True for AWS OpenSearch Service
    opensearch_verify_certs: bool = False  # True for production with valid certs
    opensearch_aws_region: str = ""        # set for AWS OpenSearch Service SigV4 auth
    opensearch_index: str = "incident_knowledge"

    # Embeddings
    embedding_model: str = "text-embedding-3-small"
    embedding_dimension: int = 1536
    azure_embedding_deployment: str = ""   # only used when llm_provider == "azure"

    # RAG — set to True after running scripts/index_documents.py
    rag_enabled: bool = False
    rag_vector_top_k: int = 10
    rag_bm25_top_k: int = 10
    rag_rerank_top_k: int = 5

    # Investigation guardrails
    min_confidence_threshold: float = Field(default=0.75, ge=0.0, le=1.0)
    max_replan_count: int = Field(default=3, ge=1)
    max_tool_calls: int = Field(default=20, ge=1)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
