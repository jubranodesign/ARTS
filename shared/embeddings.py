"""Embeddings for the vector store (provider via env; LangChain only)."""

from __future__ import annotations

import os

from langchain_google_genai import GoogleGenerativeAIEmbeddings

EMBEDDING_MODEL_NAME = "gemini-embedding-001"
EMBEDDING_MODEL_VERSION = "v1"
DEFAULT_EMBEDDINGS_PROVIDER = "gemini"


def get_embeddings_model():
    provider = (os.getenv("EMBEDDINGS_PROVIDER") or DEFAULT_EMBEDDINGS_PROVIDER).lower().strip()
    if provider != "gemini":
        raise ValueError(
            f"Unsupported EMBEDDINGS_PROVIDER={provider!r}. Supported: {DEFAULT_EMBEDDINGS_PROVIDER!r} "
            "(set GOOGLE_API_KEY)."
        )
    model = (os.getenv("EMBEDDINGS_MODEL") or EMBEDDING_MODEL_NAME).strip()
    version = (os.getenv("EMBEDDINGS_MODEL_VERSION") or EMBEDDING_MODEL_VERSION).strip()
    return GoogleGenerativeAIEmbeddings(model=model, version=version)