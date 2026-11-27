import os
import fitz  # PyMuPDF
import logging
import re
import time
import uuid
from typing import List, Dict, Any
from sqlalchemy.orm import Session, joinedload
from google.genai import types

from backend.app.config import settings
from backend.app.models import Document, Chunk
from backend.app.database import SessionLocal
from backend.app.gemini import get_gemini_client

logger = logging.getLogger("documents.service")

class _EmbeddingClient:
    """Compatibility adapter around the supported google-genai client."""

    def embed_content(self, *, model: str, content: list[str], task_type: str, output_dimensionality: int):
        response = get_gemini_client().models.embed_content(
            model=model.removeprefix("models/"),
            contents=content,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=output_dimensionality,
            ),
        )
        return {"embedding": [embedding.values for embedding in response.embeddings or []]}


genai = _EmbeddingClient()

def extract_text_from_file(file_path: str, file_type: str) -> List[Dict[str, Any]]:
    """
    Extracts text page-by-page from PDF, or returns the entire content for TXT/MD.
    Output: List[Dict] with keys: 'page_number' (1-indexed) and 'text'.
    """
    pages = []
    if file_type == "pdf":
        try:
            doc = fitz.open(file_path)
            for page_idx, page in enumerate(doc):
                text = page.get_text()
                pages.append({
                    "page_number": page_idx + 1,
                    "text": text
                })
            doc.close()
        except Exception as e:
            logger.error(f"Error reading PDF {file_path}: {str(e)}")
            raise e
    else: # txt or md
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            pages.append({
                "page_number": 1,
                "text": content
            })
        except Exception as e:
            logger.error(f"Error reading text file {file_path}: {str(e)}")
            raise e
    return pages

def chunk_pages(pages: List[Dict[str, Any]], chunk_size: int = 3000, overlap: int = 250) -> List[Dict[str, Any]]:
    """
    Splits page text into roughly 600-token chunks (about 3,000 characters),
    preserving headings and page metadata. Markdown headings start new sections.
    """
    chunks = []
    for page in pages:
        text = page["text"]
        page_num = page["page_number"]
        
        # If the page is empty, skip
        if not text.strip():
            continue
            
        section_title = None
        section_lines: List[str] = []
        sections = []
        for line in text.splitlines():
            heading = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
            if heading and section_lines:
                sections.append((section_title, "\n".join(section_lines).strip()))
                section_lines = []
            if heading:
                section_title = heading.group(2).strip()
                section_lines.append(line)
            else:
                section_lines.append(line)
        if section_lines:
            sections.append((section_title, "\n".join(section_lines).strip()))

        for title, section_text in sections:
            start = 0
            while start < len(section_text):
                end = min(start + chunk_size, len(section_text))
                if end < len(section_text):
                    boundary = max(section_text.rfind("\n", start, end), section_text.rfind(". ", start, end))
                    if boundary > start + chunk_size // 2:
                        end = boundary + 1
                chunk_text = section_text[start:end].strip()
                if chunk_text:
                    chunks.append({"text": chunk_text, "page_number": page_num, "section_title": title})
                if end >= len(section_text):
                    break
                start = max(start + 1, end - overlap)
    return chunks

def _local_mock_embeddings(texts: List[str]) -> List[List[float]]:
    import hashlib
    embeddings = []
    for text in texts:
        h = hashlib.sha256(text.encode("utf-8")).digest()
        repeated = (h * 24)[:768]
        vec = [(float(b) - 128.0) / 128.0 for b in repeated]
        embeddings.append(vec)
    return embeddings


def get_embeddings_for_texts(texts: List[str], is_query: bool = False) -> List[List[float]]:
    """
    Calls the Gemini API to get embeddings for a list of texts.
    Requires a configured Gemini API key; falls back to deterministic local embeddings when mock AI is enabled.
    """
    if not settings.GEMINI_API_KEY or settings.GEMINI_API_KEY == "your-gemini-api-key-here":
        if settings.ALLOW_MOCK_AI:
            return _local_mock_embeddings(texts)
        raise RuntimeError("GEMINI_API_KEY is required to generate searchable embeddings.")
        
    task_type = "retrieval_query" if is_query else "retrieval_document"
    
    try:
        # Gemini allows batching list of strings
        # We'll batch in size of 50 to avoid request payload limits
        batch_size = 50
        all_embeddings = []
        
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i+batch_size]
            result = genai.embed_content(
                model="models/gemini-embedding-001",
                content=batch,
                task_type=task_type,
                output_dimensionality=768
            )
            # Handle response depending on sdk version
            if "embedding" in result:
                # single or batch
                all_embeddings.extend(result["embedding"])
            else:
                # Try fallback access
                embeddings = [item for item in result.get("embeddings", [])]
                all_embeddings.extend(embeddings)
                
        if len(all_embeddings) != len(texts):
            raise RuntimeError("Embedding provider returned an unexpected number of vectors.")
        return [list(vector)[:768] for vector in all_embeddings]
    except Exception as e:
        logger.error(f"Error calling Gemini Embedding API: {str(e)}")
        if settings.ALLOW_MOCK_AI:
            logger.warning("Falling back to local mock embeddings after provider error.")
            return _local_mock_embeddings(texts)
        raise RuntimeError("Embedding generation failed; document indexing can be retried.") from e

def process_and_index_document(db: Session, document_id: str):
    """
    Background job to parse a document, extract text, chunk, embed, and store in DB.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        logger.error(f"Document {document_id} not found for background ingestion.")
        return
        
    try:
        logger.info("Document processing started", extra={"document_id": document_id})
        doc.status = "processing"
        doc.failure_reason = None
        db.commit()
        
        # 1. Extract text
        pages = extract_text_from_file(doc.storage_path, doc.file_type)
        
        # 2. Chunk text
        chunks_data = chunk_pages(pages)
        if not chunks_data:
            raise ValueError("No text extracted from document.")
            
        # 3. Compute Embeddings
        chunk_texts = [c["text"] for c in chunks_data]
        embeddings = get_embeddings_for_texts(chunk_texts, is_query=False)
        
        # 4. Save to Database
        db.query(Chunk).filter(Chunk.document_id == doc.id).delete()
        for idx, chunk_info in enumerate(chunks_data):
            db_chunk = Chunk(
                document_id=doc.id,
                text=chunk_info["text"],
                page_number=chunk_info["page_number"],
                embedding=embeddings[idx],
                section_title=chunk_info.get("section_title"),
                metadata_json={"index": idx}
            )
            db.add(db_chunk)
            
        doc.status = "completed"
        db.commit()
        logger.info("Document indexing completed", extra={"document_id": document_id, "chunk_count": len(chunks_data)})
        
    except Exception as e:
        db.rollback()
        fresh = db.query(Document).filter(Document.id == document_id).first()
        if fresh:
            fresh.status = "failed"
            fresh.failure_reason = "Document processing failed. Please retry."
            db.commit()
        logger.exception("Document processing failed", extra={"document_id": document_id})

def search_similar_chunks(db: Session, query: str, document_ids: List[str], top_k: int = 5) -> List[Chunk]:
    """
    Uses pgvector cosine-distance ordering in PostgreSQL.
    """
    if not document_ids:
        return []
        
    def _fallback_chunks():
        return db.query(Chunk).join(Document).options(joinedload(Chunk.document)).filter(
            Chunk.document_id.in_(document_ids), Document.status == "completed"
        ).limit(top_k).all()

    # Get query embedding
    if db.bind is None or db.bind.dialect.name != "postgresql":
        if settings.ALLOW_MOCK_AI:
            return _fallback_chunks()
        raise RuntimeError("Semantic search requires PostgreSQL with pgvector enabled.")
    try:
        query_embeddings = get_embeddings_for_texts([query], is_query=True)
        if not query_embeddings:
            return _fallback_chunks()
        started = time.monotonic()
        query_vec = query_embeddings[0]
        results = db.query(Chunk).join(Document).options(joinedload(Chunk.document)).filter(
            Chunk.document_id.in_(document_ids), Document.status == "completed"
        ).order_by(Chunk.embedding.cosine_distance(query_vec)).limit(top_k).all()
        logger.info("Semantic search completed", extra={"duration_ms": round((time.monotonic() - started) * 1000, 2), "result_count": len(results)})
        if not results:
            results = _fallback_chunks()
        return results
    except Exception as e:
        logger.warning("Semantic search fallback to document chunks: %s", e)
        return _fallback_chunks()

def run_document_job(document_id: str):
    """BackgroundTasks entrypoint; owns and closes its database session."""
    db = SessionLocal()
    try:
        process_and_index_document(db, document_id)
    except Exception:
        db.rollback()
        try:
            doc = db.query(Document).filter(Document.id == document_id).first()
            if doc:
                doc.status = "failed"
                doc.failure_reason = "Document processing failed. Please retry."
                db.commit()
        except Exception:
            db.rollback()
            logger.exception("Could not persist document failure status", extra={"document_id": document_id})
        logger.exception("Document background task failed", extra={"document_id": document_id})
    finally:
        db.close()
