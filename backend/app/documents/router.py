import os
from fastapi import APIRouter, BackgroundTasks, Depends, UploadFile, File, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
import uuid

from backend.app.database import get_db
from backend.app.config import settings
from backend.app.models import Document, User, Event
from backend.app.auth.jwt import get_current_user
from backend.app.documents.service import run_document_job, search_similar_chunks
import logging
import fitz
from pydantic import BaseModel

router = APIRouter()
logger = logging.getLogger("documents.api")

class DocumentResponse(BaseModel):
    id: str
    filename: str
    file_type: str
    status: str
    created_at: str
    failure_reason: str | None = None
    retry_count: int = 0

    class Config:
        from_attributes = True

class SearchQuery(BaseModel):
    query: str
    document_ids: List[str]
    top_k: int = 5

class ChunkResponse(BaseModel):
    id: str
    document_id: str
    text: str
    page_number: int | None
    
@router.post("", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Validate extension
    filename = file.filename
    if not filename:
        raise HTTPException(status_code=400, detail="A filename is required.")
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    if ext not in ["pdf", "txt", "md"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file format. Only PDF, TXT, and MD are allowed."
        )

    content = await file.read(settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024 + 1)
    if len(content) > settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Maximum upload size is {settings.MAX_UPLOAD_SIZE_MB} MB.")
    mime_ok = (ext == "pdf" and content.startswith(b"%PDF-")) or (ext == "md" and (content.startswith(b"#") or b"\n" in content)) or (ext == "txt" and b"\x00" not in content)
    if not mime_ok:
        raise HTTPException(status_code=400, detail="File content does not match its extension.")
    if ext == "pdf" and not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Invalid PDF file.")
    if ext == "pdf":
        try:
            with fitz.open(stream=content, filetype="pdf") as pdf:
                if pdf.page_count == 0:
                    raise ValueError("Empty PDF")
        except Exception:
            raise HTTPException(status_code=400, detail="The uploaded PDF is unreadable or invalid.")

    # Save with a generated name; never incorporate user path components.
    doc_id = str(uuid.uuid4())
    safe_filename = f"{doc_id}.{ext}"
    file_path = os.path.join(settings.UPLOAD_DIR, safe_filename)
    
    try:
        with open(file_path, "wb") as buffer:
            buffer.write(content)
    except Exception:
        logger.exception("Failed to persist uploaded document")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not save the uploaded file. Please try again."
        )

    # Create document record in database
    db_doc = Document(
        id=doc_id,
        user_id=current_user.id,
        filename=filename,
        file_type=ext,
        storage_path=file_path,
        status="queued"
    )
    db.add(db_doc)
    
    # Log audit event
    db_event = Event(
        user_id=current_user.id,
        event_type="upload",
        description=f"Uploaded file: {filename}"
    )
    db.add(db_event)
    db.commit()
    db.refresh(db_doc)

    logger.info("Document upload accepted", extra={"document_id": doc_id, "file_type": ext, "size_bytes": len(content)})
    background_tasks.add_task(run_document_job, doc_id)

    # Convert response datetime to string for json schema compliance
    return DocumentResponse(
        id=db_doc.id,
        filename=db_doc.filename,
        file_type=db_doc.file_type,
        status=db_doc.status,
        created_at=db_doc.created_at.isoformat(), failure_reason=db_doc.failure_reason, retry_count=db_doc.retry_count
    )

@router.get("", response_model=List[DocumentResponse])
async def list_documents(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    docs = db.query(Document).filter(Document.user_id == current_user.id).all()
    return [
        DocumentResponse(
            id=d.id,
            filename=d.filename,
            file_type=d.file_type,
            status=d.status,
            created_at=d.created_at.isoformat(), failure_reason=d.failure_reason, retry_count=d.retry_count
        )
        for d in docs
    ]

@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document_status(
    document_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    doc = db.query(Document).filter(
        Document.id == document_id, 
        Document.user_id == current_user.id
    ).first()
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found."
        )
    return DocumentResponse(
        id=doc.id,
        filename=doc.filename,
        file_type=doc.file_type,
        status=doc.status,
        created_at=doc.created_at.isoformat(), failure_reason=doc.failure_reason, retry_count=doc.retry_count
    )

@router.post("/{document_id}/retry", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
async def retry_document(
    document_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    doc = db.query(Document).filter(Document.id == document_id, Document.user_id == current_user.id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.status not in {"failed", "retrying"}:
        raise HTTPException(status_code=409, detail="Only failed documents can be retried.")
    doc.status = "queued"
    doc.failure_reason = None
    doc.retry_count += 1
    db.commit()
    background_tasks.add_task(run_document_job, doc.id)
    return DocumentResponse(id=doc.id, filename=doc.filename, file_type=doc.file_type, status=doc.status,
                            created_at=doc.created_at.isoformat(), retry_count=doc.retry_count)

@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    doc = db.query(Document).filter(
        Document.id == document_id, 
        Document.user_id == current_user.id
    ).first()
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found."
        )

    # Remove storage file from disk if it exists
    if doc.storage_path and os.path.exists(doc.storage_path):
        try:
            os.remove(doc.storage_path)
        except Exception as e:
            logger.warning("Could not remove physical storage file (%s): %s", doc.storage_path, e)

    filename = doc.filename
    db.delete(doc)

    # Log audit event
    db_event = Event(
        user_id=current_user.id,
        event_type="delete_document",
        description=f"Deleted file: {filename}"
    )
    db.add(db_event)
    db.commit()
    return None

@router.post("/search", response_model=List[ChunkResponse])
async def search_documents(
    payload: SearchQuery,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Verify candidate documents belong to the user
    count = db.query(Document).filter(
        Document.id.in_(payload.document_ids), 
        Document.user_id == current_user.id
    ).count()
    
    if count != len(payload.document_ids):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to one or more of the specified documents."
        )

    try:
        results = search_similar_chunks(db, payload.query, payload.document_ids, payload.top_k)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return [
        ChunkResponse(
            id=c.id,
            document_id=c.document_id,
            text=c.text,
            page_number=c.page_number
        )
        for c in results
    ]
