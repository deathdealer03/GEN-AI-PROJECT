import asyncio
import json
import logging

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.config import settings
from backend.app.database import Base
from backend.app.models import Chunk, Course, Document, Lesson, User


def valid_outline_payload():
    return {
        "title": "Grounded learning course",
        "description": "A course grounded in the selected study document.",
        "modules": [
            {
                "title": f"Module {module_index + 1}",
                "description": f"Source-based description for module {module_index + 1}.",
                "lessons": [
                    {
                        "title": f"Lesson {module_index + 1}.{lesson_index + 1}",
                        "objective": f"Explain source concept {module_index + 1}.{lesson_index + 1}.",
                    }
                    for lesson_index in range(2)
                ],
            }
            for module_index in range(3)
        ],
    }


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


@pytest.fixture
def course_context(monkeypatch):
    from backend.app.courses import service

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(settings, "ALLOW_MOCK_AI", False)
    monkeypatch.setattr(settings, "DEBUG", False)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()
    user = User(id="course-test-user", email="course-test@example.com")
    document = Document(
        id="course-test-document", user_id=user.id, filename="study.pdf", file_type="pdf",
        storage_path="study.pdf", status="completed",
    )
    chunk = Chunk(
        id="course-source-chunk", document_id=document.id,
        text="Source sentinel: photosynthesis converts light energy into chemical energy.",
        page_number=7, embedding=[0.1] * 768, metadata_json={"index": 0},
    )
    db.add_all([user, document, chunk])
    db.commit()

    retrieval_calls = []

    def retrieve(_db, query, document_ids, top_k=5):
        retrieval_calls.append((query, list(document_ids), top_k))
        return [chunk]

    monkeypatch.setattr(service, "search_similar_chunks", retrieve)
    try:
        yield service, db, user, document, chunk, retrieval_calls
    finally:
        db.close()
        engine.dispose()


def install_fake_model(monkeypatch, service, *responses):
    model = FakeModel(responses)
    from google.genai import types

    def fake_generate_json_content(*, model: str, contents: str, response_schema=None, response_json_schema=None):
        config_args = {"response_mime_type": "application/json"}
        if response_schema is not None:
            config_args["response_schema"] = response_schema
        if response_json_schema is not None:
            config_args["response_json_schema"] = response_json_schema
        return model_fake.generate_content(model=model, contents=contents, config=types.GenerateContentConfig(**config_args))

    model_fake = model
    monkeypatch.setattr(service, "generate_json_content", fake_generate_json_content)
    return model


def test_valid_structured_outline_is_grounded_and_persisted(course_context, monkeypatch):
    service, db, user, document, _chunk, retrieval_calls = course_context
    payload = valid_outline_payload()
    model = install_fake_model(monkeypatch, service, json.dumps(payload))

    from backend.app.courses.router import CourseCreate, create_course

    result = asyncio.run(create_course(
        CourseCreate(title_prompt="Photosynthesis course", document_ids=[document.id]), db, user
    ))

    assert result.title == payload["title"]
    assert retrieval_calls == [("Photosynthesis course", [document.id], 24)]
    first_prompt, generation_config, model_name = model.calls[0]
    assert "Source sentinel: photosynthesis" in first_prompt
    assert "Page: 7" in first_prompt
    assert "HTML, Markdown, code fences" in first_prompt
    assert generation_config.response_mime_type == "application/json"
    assert generation_config.response_schema is service.CourseOutlineGen
    assert model_name == settings.GEMINI_GENERATION_MODEL

    persisted = db.query(Course).filter_by(id=result.id).one()
    lessons = db.query(Lesson).filter_by(course_id=result.id).order_by(Lesson.module_order, Lesson.lesson_order).all()
    assert persisted.document_ids == [document.id]
    assert [lesson.module_order for lesson in lessons] == [0, 0, 1, 1, 2, 2]
    assert [lesson.lesson_order for lesson in lessons] == [0, 1, 0, 1, 0, 1]


def test_missing_top_level_fields_trigger_schema_repair(course_context, monkeypatch):
    service, db, _user, document, _chunk, _retrieval_calls = course_context
    incomplete = json.dumps({"title": "Photosynthesis course"})
    model = install_fake_model(monkeypatch, service, incomplete, json.dumps(valid_outline_payload()))

    result = service.generate_course_outline_from_docs(db, "Photosynthesis course", [document.id])

    assert len(result.modules) == 3
    assert len(model.calls) == 2
    repair_prompt, repair_config, model_name = model.calls[1]
    assert "description:missing" in repair_prompt
    assert "modules:missing" in repair_prompt
    assert "Required JSON Schema" in repair_prompt
    assert repair_config.response_schema is service.CourseOutlineGen
    assert model_name == settings.GEMINI_GENERATION_MODEL


def test_markdown_wrapped_json_is_parsed_without_repair(course_context, monkeypatch):
    service, db, _user, document, _chunk, _retrieval_calls = course_context
    wrapped = "```json\n" + json.dumps(valid_outline_payload()) + "\n```"
    model = install_fake_model(monkeypatch, service, wrapped)

    result = service.generate_course_outline_from_docs(db, "Photosynthesis course", [document.id])

    assert len(result.modules) == 3
    assert len(model.calls) == 1


@pytest.mark.parametrize("missing_field", ["module_description", "lesson_objective"])
def test_invalid_nested_schema_triggers_repair(course_context, monkeypatch, missing_field):
    service, db, _user, document, _chunk, _retrieval_calls = course_context
    invalid = valid_outline_payload()
    if missing_field == "module_description":
        invalid["modules"][0].pop("description")
    else:
        invalid["modules"][0]["lessons"][0].pop("objective")
    model = install_fake_model(monkeypatch, service, json.dumps(invalid), json.dumps(valid_outline_payload()))

    result = service.generate_course_outline_from_docs(db, "Photosynthesis course", [document.id])

    assert len(result.modules) == 3
    assert len(model.calls) == 2


@pytest.mark.parametrize("invalid_response", [
    "<span>Here is the course outline</span>",
    "Here is the JSON you requested: {\"title\":\"Photosynthesis\"}",
])
def test_html_or_prose_is_repaired_and_never_persisted(course_context, monkeypatch, caplog, invalid_response):
    service, db, user, document, _chunk, _retrieval_calls = course_context
    model = install_fake_model(monkeypatch, service, invalid_response, invalid_response)

    from backend.app.courses.router import CourseCreate, create_course

    with caplog.at_level(logging.WARNING):
        with pytest.raises(HTTPException) as error:
            asyncio.run(create_course(
                CourseCreate(title_prompt="Photosynthesis course", document_ids=[document.id]), db, user
            ))

    assert error.value.status_code == 503
    assert db.query(Course).count() == 0
    assert len(model.calls) == 2
    assert invalid_response not in caplog.text


def test_mock_ai_disabled_never_returns_a_hardcoded_outline(course_context, monkeypatch):
    service, db, _user, document, _chunk, _retrieval_calls = course_context
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "ALLOW_MOCK_AI", False)
    monkeypatch.setattr(service, "generate_json_content", lambda **kwargs: pytest.fail("Gemini should not be called without a key"))

    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is required"):
        service.generate_course_outline_from_docs(db, "Photosynthesis course", [document.id])
