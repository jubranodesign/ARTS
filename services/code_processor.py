import logging

from langchain_text_splitters import RecursiveCharacterTextSplitter
from shared.llm_factory import get_model
from shared.repo_language import (
    get_chunk_summary_prompt,
    get_splitter_kwargs,
    resolve_repo_language,
)
from shared.run_policy import get_ingest_model_provider
from utils.messages import get_clean_text

logger = logging.getLogger(__name__)


class CodeProcessor:
    def __init__(self, provider: str | None = None, summary_prompt=None):
        if summary_prompt is None:
            summary_prompt = get_chunk_summary_prompt()
        if provider is None:
            provider = get_ingest_model_provider()
        requested = resolve_repo_language()
        splitter_kwargs = get_splitter_kwargs()
        self.splitter = RecursiveCharacterTextSplitter.from_language(**splitter_kwargs)
        effective = splitter_kwargs["language"].name.lower()
        logger.info(
            "CodeProcessor splitter=%s REPO_LANGUAGE=%r pipeline_effective=%s",
            effective,
            requested,
            effective,
        )
        logger.info("CodeProcessor initializing LLM for ingestion using provider: %s", provider)
        self.llm = get_model(provider=provider, temperature=0)
        self.summary_prompt = summary_prompt

    def process(self, documents):
        """
        מקבל רשימת Documents מהסורק, חותך אותם לצ'אנקים, ומעשיר אותם
        במבנה Multi-Vector (התוכן הופך לתיאור, והקוד נשמר ב-Metadata).
        """
        if not documents:
            logger.warning("No documents to process.")
            return []

        # שלב א': חיתוך גולמי של הקבצים לצ'אנקים
        logger.info("Splitting %s files into logical chunks...", len(documents))
        chunks = self.splitter.split_documents(documents)
        logger.info("Created %s raw chunks. Starting semantic enrichment...", len(chunks))

        enriched_chunks = []
        enriched_ok = 0

        # שלב ב': מעבר על הצ'אנקים והפיכתם ל-Multi-Vector Chunks
        for i, chunk in enumerate(chunks):
            original_code = chunk.page_content
            
            try:
                # 1. בניית הפרומפט עם קוד המקור הנוכחי
                formatted_prompt = self.summary_prompt.format(code_content=original_code)
                
                # 2. פנייה ל-LLM לקבלת התיאור הסמנטי
                response = self.llm.invoke(formatted_prompt)
                semantic_description = get_clean_text(response.content).strip()
                if not semantic_description:
                    raise ValueError("LLM summary was empty")
                
                # 3. ביצוע ה-Swap באובייקט ה-Chunk הקיים:
                # אנו מזריקים את קוד המקור למילון ה-Metadata
                chunk.metadata["source_code"] = original_code
                
                # אנו דורסים את ה-page_content הראשי בתיאור הסמנטי עבור ה-Embedding
                chunk.page_content = semantic_description
                
                enriched_chunks.append(chunk)
                enriched_ok += 1
                
            except Exception as e:
                # מנגנון הגנה: אם קריאת ה-LLM נכשלת, לא שוברים את ה-Ingestion.
                # שומרים את ה-Chunk כפי שהוא (עם הקוד ב-Content) כדי שהמידע לא יאבד.
                logger.error(
                    "Error enriching chunk %s in %s: %s",
                    i,
                    chunk.metadata.get("file_name", "unknown"),
                    e,
                )
                chunk.metadata["source_code"] = original_code
                enriched_chunks.append(chunk)

        logger.info(
            "Successfully enriched %s of %s chunks for Multi-Vector RAG.",
            enriched_ok,
            len(chunks),
        )
        return enriched_chunks