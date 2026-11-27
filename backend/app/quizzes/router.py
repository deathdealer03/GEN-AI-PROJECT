from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel, field_validator
from typing import Dict, List

from backend.app.database import get_db
from backend.app.models import User, Lesson, Question, Attempt, Event, Course
from backend.app.auth.jwt import get_current_user
from backend.app.progress.service import update_topic_mastery

router = APIRouter()

class QuizSubmission(BaseModel):
    answers: Dict[str, str] # Dict[question_id, answer_text]

    @field_validator("answers")
    @classmethod
    def validate_answers(cls, answers):
        if len(answers) > 10 or any(
            not question_id.strip() or len(answer) > 5000
            for question_id, answer in answers.items()
        ):
            raise ValueError("Quiz answers must contain at most 10 entries of 5,000 characters each.")
        return answers

class QuestionGradeDetail(BaseModel):
    question_id: str
    question_text: str
    student_answer: str
    correct_answer: str
    explanation: str
    is_correct: bool

class QuizAttemptResponse(BaseModel):
    attempt_id: str
    lesson_id: str
    score: float # 0.0 to 1.0
    questions_graded: List[QuestionGradeDetail]
    updated_mastery: float

@router.post("/{lesson_id}/attempts", response_model=QuizAttemptResponse)
async def submit_quiz_attempt(
    lesson_id: str,
    submission: QuizSubmission,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Resolve lesson only through a course owned by the authenticated user.
    lesson = db.query(Lesson).join(Course).filter(Lesson.id == lesson_id, Course.user_id == current_user.id).first()
    if not lesson:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lesson not found."
        )

    # 2. Fetch questions
    questions = db.query(Question).filter(Question.lesson_id == lesson_id).all()
    if not questions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This lesson does not have any quiz questions configured."
        )
    if len(questions) < 5 or len(questions) > 10:
        raise HTTPException(status_code=500, detail="This quiz is invalid: expected 5 to 10 questions.")
    valid_question_ids = {question.id for question in questions}
    submitted_question_ids = set(submission.answers)
    if not submitted_question_ids.issubset(valid_question_ids):
        raise HTTPException(status_code=400, detail="Submission contains question IDs that do not belong to this quiz.")

    # 3. Grade questions
    graded_list = []
    correct_count = 0
    
    for q in questions:
        student_ans = submission.answers.get(q.id, "").strip()
        correct_ans = q.correct_answer.strip()
        
        is_correct = False
        if q.type == "multiple_choice":
            # Compare letter choice (A, B, C, D) case-insensitively
            is_correct = student_ans.upper() == correct_ans.upper()
        else:
            # Short answer - compare keywords case-insensitively
            student_lower = student_ans.lower()
            correct_lower = correct_ans.lower()
            
            # Match if they are identical or if the correct answer is a keyword contained inside the response
            if correct_lower in student_lower or student_lower == correct_lower:
                is_correct = True
                
        if is_correct:
            correct_count += 1
            
        graded_list.append(
            QuestionGradeDetail(
                question_id=q.id,
                question_text=q.question_text,
                student_answer=student_ans,
                correct_answer=correct_ans,
                explanation=q.explanation or "",
                is_correct=is_correct
            )
        )
        
    score = float(correct_count / len(questions))

    try:
        # Keep the attempt, mastery update, and audit event in one transaction.
        db_attempt = Attempt(
            user_id=current_user.id,
            lesson_id=lesson.id,
            score=score,
            answers=submission.answers
        )
        db.add(db_attempt)
        new_mastery = update_topic_mastery(db, current_user.id, lesson.lesson_title, score)
        db.add(Event(
            user_id=current_user.id,
            event_type="quiz_attempt",
            description=f"Attempted quiz for '{lesson.lesson_title}' - Score: {score*100:.1f}%"
        ))
        db.commit()
        db.refresh(db_attempt)
    except Exception:
        db.rollback()
        raise

    return QuizAttemptResponse(
        attempt_id=db_attempt.id,
        lesson_id=lesson.id,
        score=score,
        questions_graded=graded_list,
        updated_mastery=new_mastery
    )
