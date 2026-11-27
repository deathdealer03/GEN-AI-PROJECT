import logging
from sqlalchemy.orm import Session
from datetime import datetime
from typing import Dict, Any

from backend.app.models import Course, Lesson, Question, Attempt, Mastery

logger = logging.getLogger("progress.service")

def update_topic_mastery(db: Session, user_id: str, topic: str, quiz_score: float) -> float:
    """
    Updates the user's topic mastery score using the EMA formula:
    mastery_new = 0.7 * mastery_old + 0.3 * quiz_score
    """
    db_mastery = db.query(Mastery).filter(
        Mastery.user_id == user_id,
        Mastery.topic == topic
    ).first()
    
    if not db_mastery:
        mastery_old = 0.0
        db_mastery = Mastery(
            user_id=user_id,
            topic=topic,
            score=0.0
        )
        db.add(db_mastery)
    else:
        mastery_old = db_mastery.score
        
    mastery_new = 0.7 * mastery_old + 0.3 * quiz_score
    # Bound the score between 0.0 and 1.0
    db_mastery.score = max(0.0, min(1.0, mastery_new))
    db_mastery.updated_at = datetime.utcnow()
    
    db.flush()
    return db_mastery.score

def get_next_recommendation(db: Session, course_id: str, user_id: str) -> Dict[str, Any]:
    """
    Recommends the next step for a learner based on mastery thresholds:
    - Mastery < 0.50 -> Recommend review lesson
    - Mastery 0.50 to 0.80 -> Recommend guided practice
    - Mastery > 0.80 -> Recommend next lesson/topic
    """
    course = db.query(Course).filter(Course.id == course_id, Course.user_id == user_id).first()
    if not course:
        return {"type": "error", "message": "Course not found"}
        
    # Get all lessons in order
    lessons = db.query(Lesson).filter(Lesson.course_id == course_id).order_by(
        Lesson.module_order, Lesson.module_title, Lesson.lesson_order, Lesson.lesson_title
    ).all()
    if not lessons:
        return {
            "type": "error", 
            "message": "This course has no lessons."
        }
        
    for lesson in lessons:
        topic = lesson.lesson_title
        
        # Get mastery for this lesson's topic
        mastery = db.query(Mastery).filter(
            Mastery.user_id == user_id,
            Mastery.topic == topic
        ).first()
        
        # Scenario 1: Not started
        if not mastery:
            return {
                "type": "start_lesson",
                "lesson_id": lesson.id,
                "lesson_title": lesson.lesson_title,
                "module_title": lesson.module_title,
                "message": f"Start your learning journey with: '{lesson.lesson_title}' in {lesson.module_title}.",
                "score": 0.0
            }
            
        # Scenario 2: Weak mastery (< 0.50) -> Recommend Review
        if mastery.score < 0.50:
            return {
                "type": "review_lesson",
                "lesson_id": lesson.id,
                "lesson_title": lesson.lesson_title,
                "module_title": lesson.module_title,
                "message": f"Review suggested: You scored low on '{lesson.lesson_title}'. We recommend re-reading the lesson content before moving on.",
                "score": mastery.score
            }
            
        # Scenario 3: Medium mastery (0.50 to 0.80) -> Recommend Practice
        if mastery.score <= 0.80:
            return {
                "type": "practice_lesson",
                "lesson_id": lesson.id,
                "lesson_title": lesson.lesson_title,
                "module_title": lesson.module_title,
                "message": f"Practice suggested: You understand the basics of '{lesson.lesson_title}', but could benefit from solving the practice prompts to solidify your knowledge.",
                "score": mastery.score
            }

    # Scenario 4: All lessons have > 0.80 mastery
    return {
        "type": "course_completed",
        "message": "Congratulations! You have mastered all topics in this course. You are ready to start a new course or take a harder challenge!",
        "score": 1.0
    }
