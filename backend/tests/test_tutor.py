from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.database import Base
from backend.app.models import Course, User
from backend.app.tutor.service import TutorModelResult, validate_citation_ids, generate_tutor_response


def chunk(chunk_id, document_id, filename, page):
    return SimpleNamespace(
        id=chunk_id,
        document_id=document_id,
        page_number=page,
        text="Relevant source text",
        document=SimpleNamespace(filename=filename),
    )


def test_valid_citation_is_built_from_retrieved_chunk_metadata():
    source = chunk("c1", "d1", "notes.pdf", 4)
    result = validate_citation_ids(TutorModelResult(answer="Grounded answer", citation_chunk_ids=["c1"]), [source])
    assert result.citations[0].document_name == "notes.pdf"
    assert result.citations[0].page_number == 4


def test_model_cannot_override_retrieved_document_name_or_page():
    source = chunk("c1", "d1", "notes.pdf", 4)
    model_result = TutorModelResult.model_validate({
        "answer": "Grounded answer",
        "citation_chunk_ids": ["c1"],
        "document_name": "invented.pdf",
        "page_number": 999,
    })
    result = validate_citation_ids(model_result, [source])
    assert result.citations[0].document_name == "notes.pdf"
    assert result.citations[0].page_number == 4


def test_invented_document_or_page_cannot_be_returned_as_citation():
    source = chunk("c1", "d1", "notes.pdf", 4)
    result = validate_citation_ids(TutorModelResult(answer="Claim", citation_chunk_ids=["invented"]), [source])
    assert result.citations == []
    assert "cannot find enough information" in result.answer


def test_only_retrieved_citations_are_kept_when_model_returns_multiple_ids():
    sources = [chunk("c1", "d1", "one.pdf", 1), chunk("c2", "d2", "two.pdf", 8)]
    result = validate_citation_ids(TutorModelResult(answer="Answer", citation_chunk_ids=["c1", "bad", "c2"]), sources)
    assert [(c.document_name, c.page_number) for c in result.citations] == [("one.pdf", 1), ("two.pdf", 8)]


def test_insufficient_evidence_returns_no_citations():
    sources = [chunk("c1", "d1", "one.pdf", 1)]
    result = validate_citation_ids(TutorModelResult(answer="Not in sources", citation_chunk_ids=["c1"], insufficient_evidence=True), sources)
    assert result.citations == []
    assert "cannot find enough information" in result.answer


def test_ai_mock_requires_both_debug_and_explicit_mock_flag(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    db.add(User(id="learner", email="learner@example.com"))
    db.add(Course(id="course", user_id="learner", title="Course", document_ids=["doc"]))
    db.commit()
    source = chunk("c1", "doc", "notes.pdf", 2)
    import backend.app.tutor.service as service
    from backend.app.config import settings
    monkeypatch.setattr(service, "search_similar_chunks", lambda *args, **kwargs: [source])
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "ALLOW_MOCK_AI", False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is required"):
        generate_tutor_response(db, "course", "question", [])

    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "ALLOW_MOCK_AI", True)
    mock_result = generate_tutor_response(db, "course", "question", [])
    assert mock_result.citations[0].document_name == "notes.pdf"
    db.close()


def test_tutor_generation_uses_shared_google_genai_client_and_configured_model(monkeypatch):
    from backend.app.config import settings
    import backend.app.tutor.service as service

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    db.add(User(id="tutor-user", email="tutor@example.com"))
    db.add(Course(id="tutor-course", user_id="tutor-user", title="Course", document_ids=["doc-1"]))
    db.commit()
    source = chunk("chunk-1", "doc-1", "stored.pdf", 8)
    monkeypatch.setattr(service, "search_similar_chunks", lambda *args, **kwargs: [source])
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "unit-test-key")
    monkeypatch.setattr(settings, "GEMINI_GENERATION_MODEL", "gemini-test-model")
    monkeypatch.setattr(settings, "ALLOW_MOCK_AI", False)
    calls = []

    def fake_generate_json_content(**kwargs):
        calls.append(kwargs)
        return type("Response", (), {"text": '{"answer":"Grounded answer","citation_chunk_ids":["chunk-1"],"insufficient_evidence":false}'})()

    monkeypatch.setattr(service, "generate_json_content", fake_generate_json_content)
    result = generate_tutor_response(db, "tutor-course", "What is the key idea?", [])
    assert result.citations[0].document_name == "stored.pdf"
    assert calls[0]["model"] == "gemini-test-model"
    assert calls[0]["response_schema"] is TutorModelResult
    assert "Relevant source text" in calls[0]["contents"]
    db.close()
