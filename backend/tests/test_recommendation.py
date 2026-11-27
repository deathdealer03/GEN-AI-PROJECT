from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.database import Base
from backend.app.models import Course, Lesson, Mastery, User
from backend.app.progress.service import get_next_recommendation


def setup_course():
    engine = create_engine("sqlite:///:memory:")
    Session = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = Session()
    db.add(User(id="learner", email="learner@example.com"))
    db.add(Course(id="course", user_id="learner", title="Ordered course", document_ids=[]))
    # UUID order is intentionally opposite the intended curriculum order.
    db.add_all([
        Lesson(id="z-first", course_id="course", module_title="Module 1", module_description="First", module_order=0, lesson_title="First", lesson_order=0, objective="First", content="First"),
        Lesson(id="a-second", course_id="course", module_title="Module 2", module_description="Second", module_order=1, lesson_title="Second", lesson_order=0, objective="Second", content="Second"),
    ])
    db.commit()
    return db


def test_recommendation_threshold_boundaries_and_curriculum_order():
    db = setup_course()
    expected_first = {
        0.00: "review_lesson",
        0.49: "review_lesson",
        0.50: "practice_lesson",
        0.79: "practice_lesson",
        0.80: "practice_lesson",
    }
    for score, expected_type in expected_first.items():
        db.query(Mastery).delete()
        db.add(Mastery(user_id="learner", topic="First", score=score))
        db.commit()
        recommendation = get_next_recommendation(db, "course", "learner")
        assert recommendation["lesson_id"] == "z-first"
        assert recommendation["type"] == expected_type

    db.query(Mastery).delete()
    db.add_all([
        Mastery(user_id="learner", topic="First", score=0.81),
        Mastery(user_id="learner", topic="Second", score=0.50),
    ])
    db.commit()
    recommendation = get_next_recommendation(db, "course", "learner")
    assert recommendation["lesson_id"] == "a-second"
    assert recommendation["type"] == "practice_lesson"

    db.query(Mastery).filter(Mastery.topic == "First").update({"score": 1.0})
    db.query(Mastery).filter(Mastery.topic == "Second").update({"score": 1.0})
    db.commit()
    assert get_next_recommendation(db, "course", "learner")["type"] == "course_completed"
    db.close()


def test_legacy_equal_order_rows_do_not_fall_back_to_uuid_order():
    db = setup_course()
    db.query(Lesson).update({"module_order": 0, "lesson_order": 0})
    db.add(Mastery(user_id="learner", topic="First", score=0.49))
    db.commit()
    recommendation = get_next_recommendation(db, "course", "learner")
    # `z-first` sorts after `a-second` by ID, but its lesson title is first alphabetically.
    assert recommendation["lesson_id"] == "z-first"
    db.close()
