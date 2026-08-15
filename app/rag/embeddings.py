"""Embedding model factory — same provider abstraction as the LLM factory."""
from functools import lru_cache

from langchain_core.embeddings import Embeddings

from app.config.settings import get_settings


@lru_cache(maxsize=1)
def get_embedding_model() -> Embeddings:
    """Return a configured embedding model based on LLM_PROVIDER setting."""
    settings = get_settings()

    if settings.llm_provider == "azure":
        from langchain_openai import AzureOpenAIEmbeddings

        return AzureOpenAIEmbeddings(
            azure_deployment=settings.azure_embedding_deployment,
            azure_endpoint=settings.azure_openai_endpoint,
            api_key=settings.azure_openai_api_key,  # type: ignore[arg-type]
            api_version=settings.azure_openai_api_version,
        )

    from langchain_openai import OpenAIEmbeddings

    return OpenAIEmbeddings(
        model=settings.embedding_model,
        api_key=settings.openai_api_key,  # type: ignore[arg-type]
    )


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed a batch of documents. Returns one vector per input text."""
    return get_embedding_model().embed_documents(texts)


def embed_query(text: str) -> list[float]:
    """Embed a single query string."""
    return get_embedding_model().embed_query(text)
