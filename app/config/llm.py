"""LLM factory — swap provider via LLM_PROVIDER env var without touching agent code."""
from langchain_core.language_models import BaseChatModel

from app.config.settings import get_settings


def get_llm() -> BaseChatModel:
    """Return a configured chat model based on LLM_PROVIDER setting."""
    settings = get_settings()

    if settings.llm_provider == "azure":
        from langchain_openai import AzureChatOpenAI

        return AzureChatOpenAI(
            azure_deployment=settings.azure_openai_deployment,
            azure_endpoint=settings.azure_openai_endpoint,
            api_key=settings.azure_openai_api_key,  # type: ignore[arg-type]
            api_version=settings.azure_openai_api_version,
            temperature=0,
            max_retries=3,
        )

    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.openai_api_key,  # type: ignore[arg-type]
        temperature=0,
        max_retries=3,
    )
