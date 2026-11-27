import logging
import json
from typing import List, Dict
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from backend.app.config import settings
from backend.app.models import Course, Document, Chunk
from backend.app.documents.service import search_similar_chunks
from backend.app.gemini import generate_json_content, safe_gemini_error

logger = logging.getLogger("tutor.service")

class TutorCitation(BaseModel):
    chunk_id: str
    document_id: str
    document_name: str
    page_number: int | None

class TutorModelResult(BaseModel):
    answer: str
    citation_chunk_ids: List[str] = Field(default_factory=list)
    insufficient_evidence: bool = False

class TutorResult(BaseModel):
    answer: str
    citations: List[TutorCitation] = Field(default_factory=list)

def validate_citation_ids(result: TutorModelResult, retrieved_chunks: list[Chunk]) -> TutorResult:
    """Build citations only from chunks retrieved for the current request."""
    if result.insufficient_evidence:
        return TutorResult(answer="I cannot find enough information to answer that from the uploaded documents.")
    retrieved_by_id = {chunk.id: chunk for chunk in retrieved_chunks}
    valid_ids = list(dict.fromkeys(chunk_id for chunk_id in result.citation_chunk_ids if chunk_id in retrieved_by_id))
    if not valid_ids:
        return TutorResult(answer="I cannot find enough information to answer that from the uploaded documents.")
    citations = [
        TutorCitation(
            chunk_id=chunk_id,
            document_id=retrieved_by_id[chunk_id].document_id,
            document_name=retrieved_by_id[chunk_id].document.filename if retrieved_by_id[chunk_id].document else "Document",
            page_number=retrieved_by_id[chunk_id].page_number
        )
        for chunk_id in valid_ids
    ]
    return TutorResult(answer=result.answer, citations=citations)

def generate_tutor_response(
    db: Session,
    course_id: str,
    question: str,
    history: List[Dict[str, str]]
) -> TutorResult:
    """
    RAG-based tutor conversation. Retrieves relevant context chunks from Course documents,
    prompts Gemini to answer strictly based on them, and cites sources.
    """
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        raise ValueError("Course not found.")
        
    if not course.document_ids:
        return TutorResult(answer="I don't have any study materials uploaded for this course. Please upload documents first.")

    # 1. Retrieve top 5 similar chunks
    relevant_chunks = search_similar_chunks(db, question, course.document_ids, top_k=5)
    if not relevant_chunks:
        return TutorResult(answer="I cannot find enough information to answer that from the uploaded documents.")
    
    # 2. Format context
    context = ""
    for c in relevant_chunks:
        doc_name = c.document.filename if c.document else "Document"
        context += f"\n--- Source (Doc: {doc_name}, Page: {c.page_number}) ---\n{c.text}\n"

    # 3. Format history for context window
    history_text = ""
    for turn in history[-10:]: # Limit to last 10 turns to stay efficient
        role = "User" if turn["role"] == "user" else "Tutor"
        history_text += f"{role}: {turn['content']}\n"

    # 4. Construct System Prompt
    system_instruction = """You are a source-grounded tutor for the course.
    Your task is to answer the user's question based strictly on the retrieved source material provided below.
    
    Rules:
    1. Answer from the retrieved course material ONLY.
    2. Return JSON with answer, citation_chunk_ids, and insufficient_evidence.
    3. citation_chunk_ids may contain ONLY chunk IDs listed in the retrieved source material.
    4. Do not write document names, page numbers, or citation markers in answer text. Citation metadata is added by the application.
    5. If sources do not support the answer, set insufficient_evidence true and say so in answer.
    6. Maintain a supportive teaching tone; personalize depth, never facts.
    """

    full_prompt = f"""{system_instruction}

    RETRIEVED SOURCE MATERIAL:
    {context}

    CONVERSATION HISTORY:
    {history_text}
    User: {question}
    Tutor:"""

    if settings.ALLOW_MOCK_AI or not settings.GEMINI_API_KEY or settings.GEMINI_API_KEY == "your-gemini-api-key-here":
        if not (settings.DEBUG and settings.ALLOW_MOCK_AI):
            raise RuntimeError("GEMINI_API_KEY is required for tutor responses. Enable DEBUG and ALLOW_MOCK_AI only for local development.")
        logger.warning("Generating mock tutor response.")
        citations = [
            TutorCitation(
                chunk_id=c.id,
                document_id=c.document_id,
                document_name=c.document.filename if c.document else "Document",
                page_number=c.page_number
            )
            for c in relevant_chunks[:2]
        ]
        context_preview = f"\n\nFrom your study materials:\n> {relevant_chunks[0].text[:300]}..." if relevant_chunks else ""
        return TutorResult(
            answer=f"Here is what the study material explains regarding your question: '{question}'.{context_preview}\n\nReview the cited passages for full context.",
            citations=citations
        )

    try:
        response = generate_json_content(
            model=settings.GEMINI_GENERATION_MODEL,
            contents=full_prompt,
            response_schema=TutorModelResult,
        )
        result = TutorModelResult.model_validate_json(response.text)
        return validate_citation_ids(result, relevant_chunks)
    except Exception as e:
        logger.error("Gemini tutor request failed (%s)", type(e).__name__)
        if settings.ALLOW_MOCK_AI:
            citations = [
                TutorCitation(
                    chunk_id=c.id,
                    document_id=c.document_id,
                    document_name=c.document.filename if c.document else "Document",
                    page_number=c.page_number
                )
                for c in relevant_chunks[:2]
            ]
            return TutorResult(
                answer="Development mock: relevant source passages were retrieved. Review the cited passages for the answer.",
                citations=citations
            )
        raise RuntimeError(safe_gemini_error(e)) from None
