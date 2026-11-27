from fastapi import APIRouter, Depends, HTTPException, status
import logging
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Dict

from backend.app.database import get_db
from backend.app.models import User, Course, Event
from backend.app.auth.jwt import get_current_user
from backend.app.tutor.service import generate_tutor_response, TutorCitation

router = APIRouter()
logger = logging.getLogger("tutor.api")

class ChatTurn(BaseModel):
    role: str # "user" or "assistant"
    content: str

class TutorChatPayload(BaseModel):
    course_id: str
    question: str
    history: List[ChatTurn]

class TutorResponse(BaseModel):
    response: str
    citations: List[TutorCitation]

@router.post("/chat", response_model=TutorResponse)
async def chat_with_tutor(
    payload: TutorChatPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Verify course ownership
    course = db.query(Course).filter(
        Course.id == payload.course_id,
        Course.user_id == current_user.id
    ).first()
    
    if not course:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Course not found."
        )

    try:
        # Convert history Pydantic model list to dicts
        history_dicts = [{"role": h.role, "content": h.content} for h in payload.history]
        
        result = generate_tutor_response(
            db, 
            payload.course_id, 
            payload.question, 
            history_dicts
        )
        
        # Log event
        db_event = Event(
            user_id=current_user.id,
            event_type="tutor_chat",
            description="Submitted a tutor question."
        )
        db.add(db_event)
        db.commit()

        return TutorResponse(response=result.answer, citations=result.citations)
        
    except RuntimeError as e:
        db.rollback()
        logger.exception("Tutor service unavailable")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Tutor service is unavailable or not configured.") from e
    except Exception as e:
        db.rollback()
        logger.exception("Unexpected tutor request failure")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Tutor request failed. Please try again."
        )
