import json
import asyncio

import pytest
from pydantic import BaseModel
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.config import settings
from backend.app.database import Base
from backend.app.models import Course, Document, Lesson, Question, User
from backend.app.courses import service


def test_lesson_schema_sanitization_preserves_shape_and_is_accepted_by_gemini_sdk():
    original = service.LessonDetailGen.model_json_schema()
    cleaned = service.lesson_response_schema()

    with_default = {**original, "properties": {**original["properties"], "optional_marker": {"type": "string", "default": "x"}}}
    sanitized_with_default = service.gemini_compatible_json_schema(with_default)
    assert "default" in json.dumps(with_default)
    assert "default" not in json.dumps(sanitized_with_default)
    assert "default" not in json.dumps(cleaned)
    assert "$defs" not in cleaned and "$ref" not in json.dumps(cleaned)
    assert cleaned["required"] == original["required"]
    assert set(cleaned["properties"]) == set(original["properties"])
    assert "source_chunk_ids" not in cleaned["properties"]["quiz_questions"]["items"]["required"]

    from google.genai import types

    config = types.GenerateContentConfig(response_mime_type="application/json", response_json_schema=cleaned)
    assert config.response_json_schema == cleaned


def test_schema_sanitizer_inlines_nested_refs_and_strips_nested_defaults():
    class Child(BaseModel):
        value: str = "x"

    class Parent(BaseModel):
        items: list[Child]

    schema = Parent.model_json_schema()
    assert "default" in json.dumps(schema)
    cleaned = service.gemini_compatible_json_schema(schema)
    assert cleaned["required"] == ["items"]
    assert "required" not in cleaned["properties"]["items"]["items"]
    assert "default" not in json.dumps(cleaned)


def test_nullable_schema_is_converted_to_gemini_nullable():
    cleaned = service.gemini_compatible_json_schema({
        "type": "object", "properties": {"value": {"anyOf": [
            {"type": "string"}, {"type": "null"}
        ]}}, "required": ["value"],
    })
    assert cleaned["properties"]["value"] == {"type": "string", "nullable": True}


class FakeResponse:
    def __init__(self, text):
        self.text = text


class FakeModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def generate_content(self, *, model, contents, config=None):
        self.calls.append((contents, config, model))
        return FakeResponse(next(self.responses))


def install_fake_model(monkeypatch, model, service):
    from google.genai import types

    def fake_generate_json_content(*, model: str, contents: str, response_schema=None, response_json_schema=None):
        config_args = {"response_mime_type": "application/json"}
        if response_schema is not None:
            config_args["response_schema"] = response_schema
        if response_json_schema is not None:
            config_args["response_json_schema"] = response_json_schema
        return fake_model.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(**config_args),
        )

    fake_model = model
    monkeypatch.setattr(service, "generate_json_content", fake_generate_json_content)


def lesson_payload():
    return {
        "content": "# Grounded lesson\n\nPhotosynthesis stores light energy as chemical energy. Source: study.pdf, page 7.",
        "practice_questions": "Explain the transformation in your own words.",
        "quiz_questions": [
            ({"question_text": f"Question {i}", "type": "multiple_choice",
              "options": ["Option A", "Option B", "Option C", "Option D"], "correct_answer": "A"}
             if i < 4 else {"question_text": f"Question {i}", "type": "short_answer", "correct_answer": "chemical energy"})
            | {"explanation": "The source explains this process.", "topic": "Photosynthesis", "difficulty": "easy",
               "source_chunk_ids": ["lesson-source"]}
            for i in range(5)
        ],
    }


@pytest.fixture
def lesson_context(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(settings, "ALLOW_MOCK_AI", False)
    monkeypatch.setattr(settings, "DEBUG", False)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    user = User(id="lesson-user", email="lesson@example.com")
    document = Document(id="lesson-document", user_id=user.id, filename="study.pdf", file_type="pdf", storage_path="study.pdf", status="completed")
    course = Course(id="lesson-course", user_id=user.id, title="Photosynthesis", document_ids=[document.id])
    lesson = Lesson(id="lesson-id", course_id=course.id, module_title="Module", lesson_title="Photosynthesis", objective="Explain energy conversion", content="", source_chunk_ids=[])
    db.add_all([user, document, course, lesson])
    db.commit()
    retrieval = []
    class Source:
        id = "lesson-source"
        page_number = 7
        text = "Source sentinel: photosynthesis converts light energy into chemical energy."
        class document:
            filename = "study.pdf"
    source = Source()
    monkeypatch.setattr(service, "search_similar_chunks", lambda *args, **kwargs: retrieval.append(args[1:]) or [source])
    try:
        yield db, lesson, retrieval
    finally:
        db.close()
        engine.dispose()


def test_valid_generation_uses_grounding_and_original_pydantic_validation(lesson_context, monkeypatch):
    db, lesson, retrieval = lesson_context
    fake = FakeModel([json.dumps(lesson_payload())])
    install_fake_model(monkeypatch, fake, service)
    result = service.generate_lesson_details(db, lesson.id)
    assert len(result.quiz_questions) == 5
    assert retrieval == [("Photosynthesis Explain energy conversion", ["lesson-document"])]
    prompt, config, model_name = fake.calls[0]
    assert "Source sentinel" in prompt and "Page: 7" in prompt
    assert config.response_json_schema == service.lesson_response_schema()
    schema_question = config.response_json_schema["properties"]["quiz_questions"]["items"]
    assert model_name == settings.GEMINI_GENERATION_MODEL
    assert schema_question["properties"]["type"]["enum"] == ["multiple_choice", "short_answer"]
    assert "options" not in schema_question["required"]
    assert 'For the short_answer question, OMIT the "options" field' in prompt
    assert service.parse_lesson_details_response(json.dumps(lesson_payload())).content.startswith("# Grounded")


def test_actual_question_shapes_validate_mcq_and_omitted_options_short_answer():
    payload = lesson_payload()
    result = service.validate_lesson_details(service.LessonDetailGen.model_validate(payload), ["lesson-source"])
    assert all(question.type == "multiple_choice" and len(question.options) == 4 for question in result.quiz_questions[:4])
    short_answer = result.quiz_questions[4]
    assert short_answer.type == "short_answer"
    assert short_answer.options == []


def test_invalid_mcq_without_four_options_is_rejected():
    payload = lesson_payload()
    payload["quiz_questions"][0]["options"] = ["Only one"]
    result = service.LessonDetailGen.model_validate(payload)
    with pytest.raises(ValueError, match=r"quiz_questions\[0\]\.options: multiple-choice questions require exactly four"):
        service.validate_lesson_details(result, ["lesson-source"])


def test_invalid_short_answer_with_options_is_rejected():
    payload = lesson_payload()
    payload["quiz_questions"][4]["options"] = ["A", "B"]
    result = service.LessonDetailGen.model_validate(payload)
    with pytest.raises(ValueError, match=r"quiz_questions\[4\]\.options: short-answer questions must not contain options"):
        service.validate_lesson_details(result, ["lesson-source"])


def test_invalid_short_answer_triggers_repair_and_corrected_response_succeeds(lesson_context, monkeypatch):
    db, lesson, _ = lesson_context
    invalid = lesson_payload()
    invalid["quiz_questions"][4]["options"] = ["A", "B"]
    fake = FakeModel([json.dumps(invalid), json.dumps(lesson_payload())])
    install_fake_model(monkeypatch, fake, service)
    result = service.generate_lesson_details(db, lesson.id)
    assert result.quiz_questions[4].options == []
    assert len(fake.calls) == 2
    repair_prompt = fake.calls[1][0]
    assert "quiz_questions[4].options: short-answer questions must not contain options" in repair_prompt
    assert "Regenerate the COMPLETE lesson response" in repair_prompt
    assert "OMIT options entirely" in repair_prompt


def test_invalid_question_repair_failure_is_not_persisted(lesson_context, monkeypatch):
    db, lesson, _ = lesson_context
    invalid = lesson_payload()
    invalid["quiz_questions"][4]["options"] = ["A"]
    fake = FakeModel([json.dumps(invalid), json.dumps(invalid)])
    install_fake_model(monkeypatch, fake, service)
    from backend.app.courses.router import get_lesson_content

    with pytest.raises(HTTPException):
        asyncio.run(get_lesson_content(lesson.id, db, db.query(User).filter_by(id="lesson-user").one()))
    db.refresh(lesson)
    assert not lesson.content
    assert db.query(Question).filter_by(lesson_id=lesson.id).count() == 0
    assert len(fake.calls) == 2


def test_lesson_endpoint_keeps_answers_and_explanations_private(lesson_context, monkeypatch):
    db, lesson, _ = lesson_context
    fake = FakeModel([json.dumps(lesson_payload())])
    install_fake_model(monkeypatch, fake, service)
    from backend.app.courses.router import get_lesson_content

    response = asyncio.run(get_lesson_content(lesson.id, db, db.query(User).filter_by(id="lesson-user").one()))
    assert len(response.quiz_questions) == 5
    assert all(not hasattr(question, "correct_answer") and not hasattr(question, "explanation") for question in response.quiz_questions)
    assert db.query(Question).filter_by(lesson_id=lesson.id).count() == 5


def test_malformed_response_repairs_once_then_fails_without_returning_fake_content(lesson_context, monkeypatch):
    db, lesson, _ = lesson_context
    fake = FakeModel(["<p>not JSON</p>", "Here is the lesson: nope"])
    install_fake_model(monkeypatch, fake, service)
    with pytest.raises(RuntimeError, match="Lesson generation failed"):
        service.generate_lesson_details(db, lesson.id)
    assert len(fake.calls) == 2
    assert "not JSON" not in fake.calls[1][0]


def test_malformed_lesson_response_is_not_persisted(lesson_context, monkeypatch):
    db, lesson, _ = lesson_context
    fake = FakeModel(["<p>invalid</p>", "prose, not JSON"])
    install_fake_model(monkeypatch, fake, service)
    from backend.app.courses.router import get_lesson_content

    with pytest.raises(HTTPException):
        asyncio.run(get_lesson_content(lesson.id, db, db.query(User).filter_by(id="lesson-user").one()))
    db.refresh(lesson)
    assert not lesson.content
    assert db.query(Question).filter_by(lesson_id=lesson.id).count() == 0


def test_missing_required_field_is_repaired_and_validated(lesson_context, monkeypatch):
    db, lesson, _ = lesson_context
    incomplete = lesson_payload()
    incomplete.pop("practice_questions")
    fake = FakeModel([json.dumps(incomplete), json.dumps(lesson_payload())])
    install_fake_model(monkeypatch, fake, service)
    assert service.generate_lesson_details(db, lesson.id).practice_questions
    assert len(fake.calls) == 2


def test_no_mock_lesson_when_ai_is_disabled_even_if_debug_enabled(lesson_context, monkeypatch):
    db, lesson, _ = lesson_context
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "ALLOW_MOCK_AI", False)
    monkeypatch.setattr(service, "generate_json_content", lambda **kwargs: pytest.fail("Gemini should not be called"))
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is required"):
        service.generate_lesson_details(db, lesson.id)
