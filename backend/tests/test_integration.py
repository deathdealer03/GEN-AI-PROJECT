import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker
import io

from backend.app.database import engine, Base, SessionLocal, get_db
from backend.app.main import app
from backend.app.models import User, Document, Chunk, Attempt, Mastery, Event

client = TestClient(app)

AUTH_HEADERS = {"Authorization": "Bearer mock-jwt-token-debug"}

def test_full_learning_flow_integration(monkeypatch):
    from backend.app.config import settings
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "ALLOW_MOCK_AUTH", True)
    monkeypatch.setattr(settings, "ALLOW_MOCK_AI", True)
    test_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()
    app.dependency_overrides[get_db] = override_get_db
    import backend.app.documents.router as document_router
    import backend.app.documents.service as document_service
    monkeypatch.setattr(document_service, "SessionLocal", TestingSession)
    monkeypatch.setattr(document_service, "get_embeddings_for_texts", lambda texts, is_query=False: [[0.1] * 768 for _ in texts])
    monkeypatch.setattr(document_router, "search_similar_chunks", lambda db, query, document_ids, top_k=5: db.query(Chunk).filter(Chunk.document_id.in_(document_ids)).limit(top_k).all())
    from backend.app.courses.service import CourseOutlineGen, ModuleOutlineGen, LessonOutlineGen, LessonDetailGen, QuizQuestionGen
    import backend.app.courses.service as course_service
    monkeypatch.setattr(course_service, "search_similar_chunks", lambda db, query, document_ids, top_k=5: db.query(Chunk).filter(Chunk.document_id.in_(document_ids)).limit(top_k).all())
    outline_generator = lambda db, title_prompt, document_ids: CourseOutlineGen(
        title=title_prompt, description="Test course", modules=[ModuleOutlineGen(title=f"Module {i}", description="Basics", lessons=[LessonOutlineGen(title=f"Lesson {i}-{j}", objective="Explain learning") for j in range(2)]) for i in range(3)])
    lesson_generator = lambda db, lesson_id: LessonDetailGen(
        content="Lesson about supervised learning.", practice_questions="Try an example.", quiz_questions=[QuizQuestionGen(
            question_text=f"Question {i}", type="multiple_choice" if i < 4 else "short_answer",
            options=["A", "B", "C", "D"] if i < 4 else [], correct_answer="A" if i < 4 else "learning",
            explanation="Explanation", topic="Learning", difficulty="easy") for i in range(5)])
    import backend.app.courses.router as course_router
    monkeypatch.setattr(course_router, "generate_course_outline_from_docs", outline_generator)
    monkeypatch.setattr(course_router, "generate_lesson_details", lesson_generator)
    import backend.app.tutor.service as tutor_service
    monkeypatch.setattr(tutor_service, "search_similar_chunks", lambda db, query, document_ids, top_k=5: db.query(Chunk).filter(Chunk.document_id.in_(document_ids)).limit(top_k).all())
    from backend.app.tutor.service import TutorResult, TutorCitation
    import backend.app.tutor.router as tutor_router
    monkeypatch.setattr(tutor_router, "generate_tutor_response", lambda db, course_id, question, history: TutorResult(
        answer="Grounded answer", citations=[TutorCitation(chunk_id="fixture-chunk", document_id="fixture-doc", document_name="ml_notes.md", page_number=1)]))
    # 1. Health check
    res = client.get("/")
    assert res.status_code == 200
    assert res.json()["status"] == "healthy"

    # 2. Upload text document
    content = b"# Machine Learning Basics\n\nSupervised learning uses labeled datasets to train algorithms to classify data or predict outcomes accurately. Gradient descent is an optimization algorithm used to minimize loss functions."
    file = io.BytesIO(content)
    upload_res = client.post(
        "/documents",
        files={"file": ("ml_notes.md", file, "text/markdown")},
        headers=AUTH_HEADERS
    )
    assert upload_res.status_code == 201
    doc_data = upload_res.json()
    doc_id = doc_data["id"]
    assert doc_data["filename"] == "ml_notes.md"

    # BackgroundTasks processes the fixture through the real extraction/chunking path without an external embedding provider.
    db = TestingSession()
    doc = db.query(Document).filter(Document.id == doc_id).first()
    assert doc.status == "completed"
    assert db.query(Chunk).filter(Chunk.document_id == doc_id).count() > 0
    db.close()

    # 3. List documents
    list_res = client.get("/documents", headers=AUTH_HEADERS)
    assert list_res.status_code == 200
    docs = list_res.json()
    assert any(d["id"] == doc_id for d in docs)

    # 4. Search documents
    search_res = client.post(
        "/documents/search",
        json={"query": "gradient descent", "document_ids": [doc_id], "top_k": 2},
        headers=AUTH_HEADERS
    )
    assert search_res.status_code == 200
    chunks_found = search_res.json()
    assert len(chunks_found) > 0

    # 5. Generate course outline
    import backend.app.courses.router as course_router
    monkeypatch.setattr(course_router, "generate_course_outline_from_docs", lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("private database detail")))
    sanitized_error = client.post("/courses/generate", json={"title_prompt": "A course", "document_ids": [doc_id]}, headers=AUTH_HEADERS)
    assert sanitized_error.status_code == 500
    assert "private database detail" not in sanitized_error.text
    monkeypatch.setattr(course_router, "generate_course_outline_from_docs", outline_generator)
    course_gen_res = client.post(
        "/courses/generate",
        json={"title_prompt": "Intro to Machine Learning", "document_ids": [doc_id]},
        headers=AUTH_HEADERS
    )
    assert course_gen_res.status_code == 201, course_gen_res.text
    course_id = course_gen_res.json()["id"]

    # 6. Fetch course details
    course_detail_res = client.get(f"/courses/{course_id}", headers=AUTH_HEADERS)
    assert course_detail_res.status_code == 200
    course_detail = course_detail_res.json()
    assert len(course_detail["modules"]) > 0
    assert course_detail["modules"][0]["module_order"] == 0
    assert course_detail["modules"][0]["description"] == "Basics"
    assert [lesson["lesson_order"] for lesson in course_detail["modules"][0]["lessons"]] == [0, 1]
    first_lesson_id = course_detail["modules"][0]["lessons"][0]["id"]

    # 7. Generate & get lesson content
    lesson_res = client.get(f"/courses/lessons/{first_lesson_id}", headers=AUTH_HEADERS)
    assert lesson_res.status_code == 200
    lesson_data = lesson_res.json()
    assert "content" in lesson_data
    assert 5 <= len(lesson_data["quiz_questions"]) <= 10
    assert all("correct_answer" not in question and "explanation" not in question for question in lesson_data["quiz_questions"])

    # 8. Chat with Tutor
    tutor_res = client.post(
        "/tutor/chat",
        json={
            "course_id": course_id,
            "question": "What is gradient descent?",
            "history": []
        },
        headers=AUTH_HEADERS
    )
    assert tutor_res.status_code == 200
    assert "response" in tutor_res.json()

    # 9. Submit a weak attempt, then two stronger attempts on the same topic.
    quiz_questions = lesson_data["quiz_questions"]
    first_question = quiz_questions[0]
    weak_answers = {question["id"]: "wrong" for question in quiz_questions}
    quiz_res = client.post(
        f"/quizzes/{first_lesson_id}/attempts",
        json={"answers": weak_answers},
        headers=AUTH_HEADERS
    )
    assert quiz_res.status_code == 200
    quiz_data = quiz_res.json()
    assert quiz_data["score"] == 0.0
    assert quiz_data["updated_mastery"] == 0.0
    assert quiz_data["questions_graded"][0]["correct_answer"] == "A"
    weak_recommendation = client.get(f"/progress/recommendation?course_id={course_id}", headers=AUTH_HEADERS)
    assert weak_recommendation.json()["type"] == "review_lesson"

    perfect_answers = {
        question["id"]: ("learning" if question["type"] == "short_answer" else "A")
        for question in quiz_questions
    }
    second_attempt = client.post(f"/quizzes/{first_lesson_id}/attempts", json={"answers": perfect_answers}, headers=AUTH_HEADERS)
    assert second_attempt.status_code == 200
    assert second_attempt.json()["score"] == 1.0
    assert abs(second_attempt.json()["updated_mastery"] - 0.3) < 1e-8
    third_attempt = client.post(f"/quizzes/{first_lesson_id}/attempts", json={"answers": perfect_answers}, headers=AUTH_HEADERS)
    assert third_attempt.status_code == 200
    assert third_attempt.json()["score"] == 1.0
    assert abs(third_attempt.json()["updated_mastery"] - 0.51) < 1e-8
    db = TestingSession()
    persisted_attempts = db.query(Attempt).filter_by(user_id="00000000-0000-0000-0000-000000000000", lesson_id=first_lesson_id).order_by(Attempt.created_at, Attempt.id).all()
    persisted_mastery = db.query(Mastery).filter_by(user_id="00000000-0000-0000-0000-000000000000", topic=lesson_data["lesson_title"]).first()
    assert sorted(attempt.score for attempt in persisted_attempts) == [0.0, 1.0, 1.0]
    assert abs(persisted_mastery.score - 0.51) < 1e-8
    assert db.query(Event).filter_by(user_id="00000000-0000-0000-0000-000000000000", event_type="quiz_attempt").count() == 3
    db.close()

    # 10. Check progress & recommendations
    progress_res = client.get("/progress", headers=AUTH_HEADERS)
    assert progress_res.status_code == 200
    progress_data = progress_res.json()
    assert len(progress_data["masteries"]) > 0

    rec_res = client.get(f"/progress/recommendation?course_id={course_id}", headers=AUTH_HEADERS)
    assert rec_res.status_code == 200
    rec_data = rec_res.json()
    assert rec_data["type"] == "practice_lesson"

    # Invalid IDs are rejected before any new attempt or mastery update.
    invalid_res = client.post(f"/quizzes/{first_lesson_id}/attempts", json={"answers": {"not-a-question": "A"}}, headers=AUTH_HEADERS)
    assert invalid_res.status_code == 400

    # A failure during mastery calculation rolls the whole quiz transaction back.
    db = TestingSession()
    mastery_before_failure = db.query(Mastery).filter_by(user_id="00000000-0000-0000-0000-000000000000").first().score
    db.close()
    import backend.app.quizzes.router as quiz_router
    monkeypatch.setattr(quiz_router, "update_topic_mastery", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("forced failure")))
    failing_client = TestClient(app, raise_server_exceptions=False)
    failed_attempt = failing_client.post(f"/quizzes/{first_lesson_id}/attempts", json={"answers": perfect_answers}, headers=AUTH_HEADERS)
    assert failed_attempt.status_code == 500
    db = TestingSession()
    assert db.query(Attempt).count() == 3
    assert db.query(Mastery).filter_by(user_id="00000000-0000-0000-0000-000000000000").first().score == mastery_before_failure
    db.close()

    # A second user cannot read another user's documents, course, lesson, quiz, or progress.
    from backend.app.models import Course, Lesson
    other = User(id="other-user", email="other@example.com")
    other_doc = Document(id="other-document", user_id=other.id, filename="private.pdf", file_type="pdf", storage_path="/private.pdf", status="completed")
    other_course = Course(id="other-course", user_id=other.id, title="Private course", document_ids=[other_doc.id])
    other_lesson = Lesson(id="other-lesson", course_id=other_course.id, module_title="Private module", lesson_title="Private lesson", objective="Private", content="Private", module_order=0, lesson_order=0)
    other_doc_id, other_course_id, other_lesson_id = other_doc.id, other_course.id, other_lesson.id
    db = TestingSession()
    db.add_all([other, other_doc, other_course, other_lesson, Mastery(user_id=other.id, topic="Private lesson", score=0.9)])
    db.commit()
    db.close()
    assert client.get(f"/documents/{other_doc_id}", headers=AUTH_HEADERS).status_code == 404
    assert client.get(f"/courses/{other_course_id}", headers=AUTH_HEADERS).status_code == 404
    assert client.get(f"/courses/lessons/{other_lesson_id}", headers=AUTH_HEADERS).status_code == 403
    assert client.post(f"/quizzes/{other_lesson_id}/attempts", json={"answers": {}}, headers=AUTH_HEADERS).status_code == 404
    assert client.post("/documents/search", json={"query": "private", "document_ids": [other_doc_id]}, headers=AUTH_HEADERS).status_code == 403
    assert client.post("/tutor/chat", json={"course_id": other_course_id, "question": "private", "history": []}, headers=AUTH_HEADERS).status_code == 404
    assert client.get(f"/progress/recommendation?course_id={other_course_id}", headers=AUTH_HEADERS).status_code == 404
    progress = client.get("/progress", headers=AUTH_HEADERS).json()
    assert all(item["topic"] != "Private lesson" for item in progress["masteries"])
    app.dependency_overrides.clear()
    test_engine.dispose()
