import os
import re

from app.core.logging_config import get_logger
from app.services.rag import bm25
from app.services.rag.knowledge_loader import all_chunks
from app.services.rag.vector_store import search_documents
from app.utils.language import detect_language


logger = get_logger("rag.retriever")

# A distance above this is treated as "not actually relevant" and
# filtered out rather than forced into the prompt. Chroma's default
# embedding function uses squared-L2 distance, where lower is closer;
# this cutoff was picked empirically against the curated knowledge
# base topics -- it can be tuned as the knowledge base grows.
# Measured on this project's own knowledge base (28 Oct 2026): English questions the
# base covers scored 0.55-0.92, English questions it does NOT cover scored 1.1-1.55.
# 1.6 let wrong matches through (e.g. a drug-dose question matched the generic
# pain-medicine page), so the default is now 1.0. Tune with RAG_DISTANCE_CUTOFF in .env
# after re-running calibrate.py. Lower = stricter = more "I don't have that" answers.
RELEVANCE_DISTANCE_CUTOFF = float(os.getenv("RAG_DISTANCE_CUTOFF", "1.0"))


_TRANSLATE_PROMPT = (
    "Translate the user's message into short, plain English for a medical knowledge-base "
    "search. Output ONLY the English text. Do not answer it, explain it, or add anything."
)


def to_english_for_search(query: str) -> str:
    """
    The embedding model is English-focused: Hindi / Marathi questions found nothing
    at all in calibration, Hinglish matched weakly. So non-English queries are
    translated to English first (one short LLM call). If that fails for any reason
    the original query is used, so retrieval never breaks because of translation.
    Only the SEARCH query is translated; the user's message and the reply language
    are untouched.
    """

    if detect_language(query) == "en":
        return query

    try:
        from app.services.llm.client import generate

        translated = (generate([{"role": "user", "content": query}], _TRANSLATE_PROMPT) or "").strip()
    except Exception:
        return query

    if not translated or len(translated) > 300:
        return query

    return translated


def retrieve(query: str, top_k: int = 3):
    """
    Run the retrieval pipeline: embed the query, run similarity
    search, and filter out weak matches.

    Returns a list of structured chunk dicts:
        {
            "text": ...,
            "source": ...,
            "title": ...,
            "category": ...,
            "section": ...,
            "chunk_id": ...,
            "distance": ...,
            "relevance_score": 0..1 (higher = more relevant)
        }
    """

    query = (query or "").strip()

    if not query:
        return []

    english = to_english_for_search(query)

    # Hybrid search: meaning (vectors) plus exact words (BM25), merged by rank.
    ranked = [_vector_hits(english, top_k * 2), _keyword_hits(english, top_k * 2)]

    scores, chunks = {}, {}
    for hits in ranked:
        for rank, chunk in enumerate(hits):
            key = chunk["chunk_id"]
            scores[key] = scores.get(key, 0.0) + 1.0 / (60 + rank)
            chunks.setdefault(key, chunk)

    best = sorted(scores, key=lambda key: -scores[key])[:top_k]
    return [chunks[key] for key in best]


# Everyday wording that shares no words with the medical text.
_SYNONYMS = {
    r"\bloose motions?\b|\bloosies\b|\brunning stomach\b": "diarrhoea",
    r"\bdiarrhea\b": "diarrhoea",
    r"\bsugar (disease|problem)\b|\bhigh sugar\b": "diabetes",
    r"\bbp\b|\bhigh blood pressure\b": "hypertension",
    r"\bhopeless\w*\b|\bno interest\b": "depression",
    r"\b(low )?(haemoglobin|hemoglobin)\b|\banemia\b": "anaemia",
}


def _plain_words(query: str) -> str:
    """If everyday wording names a known condition, search for that condition."""
    found = [term for pattern, term in _SYNONYMS.items() if re.search(pattern, query, re.I)]
    return " ".join(found) or query


def _keyword_hits(query: str, limit: int) -> list:

    try:
        corpus = all_chunks()
        texts = [f"{c['title']} {c['section']} {c['text']}" for c in corpus]
        hits = bm25.search(_plain_words(query), texts, top_k=limit, min_match=0.5)
    except Exception as error:
        logger.warning("keyword search failed: %s", type(error).__name__)
        return []

    return [
        {**corpus[index], "distance": None, "relevance_score": round(min(1.0, score / 10), 3)}
        for index, score in hits
    ]


def _vector_hits(query: str, limit: int) -> list:

    try:
        raw_results = search_documents(query, top_k=limit)
    except Exception as error:
        # For example the embedding model could not be downloaded: keyword search still works.
        logger.warning("vector search failed: %s", type(error).__name__)
        return []

    retrieved = []

    for result in raw_results:

        document = result.get("document", "")
        distance = result.get("distance")

        if not document:
            continue

        if distance is not None and distance > RELEVANCE_DISTANCE_CUTOFF:
            continue

        metadata = result.get("metadata", {}) or {}

        relevance_score = None
        if distance is not None:
            relevance_score = round(max(0.0, 1 - (distance / (RELEVANCE_DISTANCE_CUTOFF * 2))), 3)

        retrieved.append({
            "text": document,
            "source": metadata.get("source", "unknown"),
            "title": metadata.get("title", metadata.get("source", "Knowledge base")),
            "category": metadata.get("category", "General"),
            "section": metadata.get("section", "General"),
            "source_name": metadata.get("source_name", ""),
            "url": metadata.get("url", ""),
            "chunk_id": result.get("chunk_id"),
            "distance": distance,
            "relevance_score": relevance_score
        })

    return retrieved


def build_context_and_sources(chunks: list):
    """
    Turn retrieved chunks into:
      - a citation-annotated context block to feed the LLM, e.g.
        "[1] Understanding Fever in Adults - Self-Care Measures\n<text>"
      - a de-duplicated, UI-safe list of sources actually used,
        e.g. [{"title": "...", "category": "...", "section": "..."}]

    De-duplicates by (title, section) so citing two chunks from the
    same section doesn't show the same source card twice.
    """

    if not chunks:
        return "", []

    context_parts = []
    sources = []
    seen = set()

    citation_number = 0

    for chunk in chunks:

        key = (chunk["title"], chunk["section"])

        if key not in seen:
            citation_number += 1
            seen.add(key)

            sources.append({
                "title": chunk["title"],
                "category": chunk["category"],
                "section": chunk["section"],
                "source_name": chunk.get("source_name", ""),
                "url": chunk.get("url", ""),
                "relevance_score": chunk["relevance_score"]
            })

        context_parts.append(
            f"[{citation_number}] {chunk['title']} - {chunk['section']}\n{chunk['text']}"
        )

    context_block = "\n\n".join(context_parts)

    return context_block, sources


def retrieve_medical_context(query: str, top_k: int = 3):
    """
    Backward-compatible helper used by agents: returns
    (context_text_for_prompt, sources_list_for_ui).
    """

    chunks = retrieve(query, top_k=top_k)

    return build_context_and_sources(chunks)
