from fastapi import APIRouter, Depends, HTTPException, status
import logging
from sqlalchemy.orm import Session
from typing import List
from pydantic import BaseModel

from backend.app.database import get_db
from backend.app.models import Course, Lesson, Question, Document, User, Event
from backend.app.auth.jwt import get_current_user
from backend.app.courses.service import generate_course_outline_from_docs, generate_lesson_details

router = APIRouter()
logger = logging.getLogger("courses.api")

# Pydantic Schemas
class CourseCreate(BaseModel):
    title_prompt: str
    document_ids: List[str]

class LessonOutlineResponse(BaseModel):
    id: str
    lesson_title: str
    objective: str
    has_content: bool
    lesson_order: int

class ModuleResponse(BaseModel):
    module_title: str
    description: str
    module_order: int
    lessons: List[LessonOutlineResponse]

class CourseDetailResponse(BaseModel):
    id: str
    title: str
    description: str
    document_ids: List[str]
    created_at: str
    modules: List[ModuleResponse]

class CourseListItem(BaseModel):
    id: str
    title: str
    description: str
    created_at: str

    class Config:
        from_attributes = True

class QuizQuestionResponse(BaseModel):
    id: str
    question_text: str
    type: str
    options: List[str] | None
    difficulty: str
    source_chunk_ids: List[str] = []

class LessonDetailResponse(BaseModel):
    id: str
    course_id: str
    module_title: str
    lesson_title: str
    objective: str
    content: str
    practice_questions: str | None
    quiz_questions: List[QuizQuestionResponse]

@router.post("/generate", response_model=CourseListItem, status_code=status.HTTP_201_CREATED)
async def create_course(
    payload: CourseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if not payload.document_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one document ID must be specified to generate a course."
        )
    if len(payload.document_ids) != len(set(payload.document_ids)):
        raise HTTPException(status_code=400, detail="Duplicate document IDs are not allowed.")

    # Verify documents exist and belong to the user
    docs = db.query(Document).filter(
        Document.id.in_(payload.document_ids),
        Document.user_id == current_user.id
    ).all()
    
    if len(docs) != len(payload.document_ids):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to one or more selected documents."
        )
        
    for doc in docs:
        if doc.status != "completed":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Document '{doc.filename}' is still processing. Please wait for completion."
            )

    try:
        # Generate course structure/outline
        outline = generate_course_outline_from_docs(db, payload.title_prompt, payload.document_ids)
        if not 3 <= len(outline.modules) <= 5 or any(not 2 <= len(module.lessons) <= 3 for module in outline.modules):
            raise ValueError("Generated outline must contain 3-5 modules with 2-3 lessons each.")
        
        # Save Course
        db_course = Course(
            user_id=current_user.id,
            title=outline.title,
            description=outline.description,
            document_ids=payload.document_ids
        )
        db.add(db_course)
        db.flush() # Populate db_course.id
        
        # Save modules and lessons
        for module_order, module in enumerate(outline.modules):
            for lesson_order, lesson_outline in enumerate(module.lessons):
                db_lesson = Lesson(
                    course_id=db_course.id,
                    module_title=module.title,
                    module_description=module.description,
                    module_order=module_order,
                    lesson_title=lesson_outline.title,
                    lesson_order=lesson_order,
                    objective=lesson_outline.objective,
                    content="", # Generate on demand
                    practice_questions=""
                )
                db.add(db_lesson)

        # Log event
        db_event = Event(
            user_id=current_user.id,
            event_type="generate_course",
            description="Generated a course outline."
        )
        db.add(db_event)
        db.commit()
        db.refresh(db_course)

        return CourseListItem(
            id=db_course.id,
            title=db_course.title,
            description=db_course.description or "",
            created_at=db_course.created_at.isoformat()
        )
        
    except RuntimeError as e:
        db.rollback()
        logger.error("Course outline generation service failed (%s)", type(e).__name__)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Course generation service is unavailable or not configured.") from None
    except Exception as e:
        db.rollback()
        logger.exception("Unexpected course outline generation failure")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Course generation failed. Please try again."
        )

@router.get("", response_model=List[CourseListItem])
async def list_courses(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    courses = db.query(Course).filter(Course.user_id == current_user.id).all()
    return [
        CourseListItem(
            id=c.id,
            title=c.title,
            description=c.description or "",
            created_at=c.created_at.isoformat()
        )
        for c in courses
    ]

@router.get("/{course_id}", response_model=CourseDetailResponse)
async def get_course_details(
    course_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    course = db.query(Course).filter(
        Course.id == course_id,
        Course.user_id == current_user.id
    ).first()
    
    if not course:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Course not found."
        )

    # Group lessons by modules
    lessons = db.query(Lesson).filter(Lesson.course_id == course_id).order_by(
        Lesson.module_order, Lesson.module_title, Lesson.lesson_order, Lesson.lesson_title
    ).all()
    
    modules_dict = {}
    for lesson in lessons:
        mod_title = lesson.module_title
        if mod_title not in modules_dict:
            modules_dict[mod_title] = {
                "title": mod_title,
                "description": lesson.module_description or "",
                "module_order": lesson.module_order,
                "lessons": []
            }
            
        modules_dict[mod_title]["lessons"].append(
            LessonOutlineResponse(
                id=lesson.id,
                lesson_title=lesson.lesson_title,
                objective=lesson.objective,
                has_content=bool(lesson.content),
                lesson_order=lesson.lesson_order
            )
        )
        
    modules_list = [
        ModuleResponse(
            module_title=m["title"],
            description=m["description"],
            module_order=m["module_order"],
            lessons=m["lessons"]
        )
        for m in sorted(modules_dict.values(), key=lambda item: item["module_order"])
    ]

    return CourseDetailResponse(
        id=course.id,
        title=course.title,
        description=course.description or "",
        document_ids=course.document_ids,
        created_at=course.created_at.isoformat(),
        modules=modules_list
    )

@router.get("/lessons/{lesson_id}", response_model=LessonDetailResponse)
async def get_lesson_content(
    lesson_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Verify course ownership
    lesson = db.query(Lesson).filter(Lesson.id == lesson_id).first()
    if not lesson:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lesson not found."
        )
        
    course = db.query(Course).filter(
        Course.id == lesson.course_id,
        Course.user_id == current_user.id
    ).first()
    
    if not course:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this lesson."
        )

    # On-demand content generation
    if not lesson.content:
        try:
            details = generate_lesson_details(db, lesson_id)
            if not 5 <= len(details.quiz_questions) <= 10:
                raise ValueError("Generated lesson must contain 5 to 10 quiz questions.")
            lesson.content = details.content
            lesson.practice_questions = details.practice_questions
            
            # Save generated quiz questions
            for q in details.quiz_questions:
                db_question = Question(
                    lesson_id=lesson.id,
                    question_text=q.question_text,
                    type=q.type,
                    options=q.options,
                    correct_answer=q.correct_answer,
                    explanation=q.explanation,
                    topic=q.topic,
                    difficulty=q.difficulty,
                    source_chunk_ids=q.source_chunk_ids or lesson.source_chunk_ids
                )
                db.add(db_question)
                
            db.commit()
            db.refresh(lesson)
        except RuntimeError as e:
            db.rollback()
            logger.exception("Lesson generation service failed")
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Lesson generation service is unavailable or not configured.") from e
        except Exception as e:
            db.rollback()
            logger.error("Unexpected lesson generation failure (%s)", type(e).__name__)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Lesson generation failed. Please try again."
            )

    # Fetch quiz questions
    questions = db.query(Question).filter(Question.lesson_id == lesson_id).all()
    
    return LessonDetailResponse(
        id=lesson.id,
        course_id=lesson.course_id,
        module_title=lesson.module_title,
        lesson_title=lesson.lesson_title,
        objective=lesson.objective,
        content=lesson.content,
        practice_questions=lesson.practice_questions,
        quiz_questions=[
            QuizQuestionResponse(
                id=q.id,
                question_text=q.question_text,
                type=q.type,
                options=q.options,
                difficulty=q.difficulty,
                source_chunk_ids=q.source_chunk_ids or lesson.source_chunk_ids or []
            )
            for q in questions
        ]
    )
