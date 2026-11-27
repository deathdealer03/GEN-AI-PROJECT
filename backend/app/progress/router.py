from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload
from pydantic import BaseModel
from typing import List, Dict, Any

from backend.app.database import get_db
from backend.app.models import User, Mastery, Attempt, Lesson, Course
from backend.app.auth.jwt import get_current_user
from backend.app.progress.service import get_next_recommendation

router = APIRouter()

class MasteryResponse(BaseModel):
    topic: str
    score: float
    updated_at: str

    class Config:
        from_attributes = True

class AttemptListItem(BaseModel):
    id: str
    lesson_id: str
    lesson_title: str
    score: float
    created_at: str

class RecommendationResponse(BaseModel):
    type: str  # "start_lesson", "review_lesson", "practice_lesson", "course_completed", "error"
    lesson_id: str | None = None
    lesson_title: str | None = None
    module_title: str | None = None
    message: str
    score: float

class ProgressReportResponse(BaseModel):
    masteries: List[MasteryResponse]
    recent_attempts: List[AttemptListItem]

@router.get("", response_model=ProgressReportResponse)
async def get_progress_report(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Fetch masteries
    mastery_records = db.query(Mastery).filter(Mastery.user_id == current_user.id).all()
    
    # Fetch attempts
    attempts = db.query(Attempt).options(joinedload(Attempt.lesson)).filter(Attempt.user_id == current_user.id).order_by(Attempt.created_at.desc()).limit(100).all()
    
    recent_attempts = []
    for att in attempts:
        lesson_title = att.lesson.lesson_title if att.lesson else "Unknown Lesson"
        recent_attempts.append(
            AttemptListItem(
                id=att.id,
                lesson_id=att.lesson_id,
                lesson_title=lesson_title,
                score=att.score,
                created_at=att.created_at.isoformat()
            )
        )

    return ProgressReportResponse(
        masteries=[
            MasteryResponse(
                topic=m.topic,
                score=m.score,
                updated_at=m.updated_at.isoformat()
            )
            for m in mastery_records
        ],
        recent_attempts=recent_attempts
    )

@router.get("/recommendation", response_model=RecommendationResponse)
async def get_course_recommendation(
    course_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Verify course ownership
    course = db.query(Course).filter(
        Course.id == course_id,
        Course.user_id == current_user.id
    ).first()
    
    if not course:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Course not found."
        )

    rec = get_next_recommendation(db, course_id, current_user.id)
    
    if rec["type"] == "error":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=rec["message"]
        )
        
    return RecommendationResponse(
        type=rec["type"],
        lesson_id=rec.get("lesson_id"),
        lesson_title=rec.get("lesson_title"),
        module_title=rec.get("module_title"),
        message=rec["message"],
        score=rec.get("score", 0.0)
    )
