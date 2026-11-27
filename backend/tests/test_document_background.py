import io
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.config import settings
from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models import Chunk, Document, User


AUTH_HEADERS = {"Authorization": "Bearer mock-jwt-token-debug"}
MOCK_USER_ID = "00000000-0000-0000-0000-000000000000"


class TrackingSession(Session):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.was_closed = False

    def close(self):
        self.was_closed = True
        super().close()


@pytest.fixture
def local_app(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "ALLOW_MOCK_AUTH", True)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    request_sessions = []

    def override_get_db():
        db = TestSession()
        request_sessions.append(db)
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app), TestSession, request_sessions, tmp_path
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def upload_text(client):
    return client.post(
        "/documents",
        files={"file": ("notes.txt", io.BytesIO(b"A short document for background processing."), "text/plain")},
        headers=AUTH_HEADERS,
    )


def seed_document(session_factory, *, owner_id=MOCK_USER_ID, status_value="failed", storage_path="fixture.txt"):
    db = session_factory()
    if not db.query(User).filter_by(id=owner_id).first():
        db.add(User(id=owner_id, email=f"{owner_id}@example.com"))
    document = Document(
        id=str(uuid.uuid4()), user_id=owner_id, filename="fixture.txt", file_type="txt",
        storage_path=storage_path, status=status_value,
    )
    db.add(document)
    db.commit()
    document_id = document.id
    db.close()
    return document_id


def test_upload_schedules_processing_after_persisting_document(local_app, monkeypatch):
    client, session_factory, _, _ = local_app
    scheduled = []
    import backend.app.documents.router as router

    monkeypatch.setattr(router, "run_document_job", lambda document_id: scheduled.append(document_id))
    response = upload_text(client)

    assert response.status_code == 201
    document_id = response.json()["id"]
    assert response.json()["status"] == "queued"
    assert scheduled == [document_id]
    db = session_factory()
    document = db.query(Document).filter_by(id=document_id).one()
    assert document.status == "queued"
    db.close()


def test_background_processing_completes_with_its_own_closed_session(local_app, monkeypatch):
    client, session_factory, request_sessions, _ = local_app
    background_sessions = []
    BackgroundSession = sessionmaker(
        autocommit=False, autoflush=False, bind=session_factory.kw["bind"], class_=TrackingSession
    )

    def background_session_factory():
        db = BackgroundSession()
        background_sessions.append(db)
        return db

    import backend.app.documents.service as service

    monkeypatch.setattr(service, "SessionLocal", background_session_factory)
    monkeypatch.setattr(service, "get_embeddings_for_texts", lambda texts, is_query=False: [[0.2] * 768 for _ in texts])
    response = upload_text(client)
    assert response.status_code == 201
    document_id = response.json()["id"]

    db = session_factory()
    document = db.query(Document).filter_by(id=document_id).one()
    assert document.status == "completed"
    assert db.query(Chunk).filter_by(document_id=document_id).count() > 0
    db.close()

    assert len(background_sessions) == 1
    assert background_sessions[0].was_closed
    assert all(background_sessions[0] is not request_db for request_db in request_sessions)


def test_background_processing_failure_sets_safe_failed_status(local_app, monkeypatch):
    _, session_factory, _, tmp_path = local_app
    file_path = tmp_path / "broken.txt"
    file_path.write_text("text", encoding="utf-8")
    document_id = seed_document(session_factory, status_value="queued", storage_path=str(file_path))
    background_sessions = []
    BackgroundSession = sessionmaker(
        autocommit=False, autoflush=False, bind=session_factory.kw["bind"], class_=TrackingSession
    )

    def background_session_factory():
        db = BackgroundSession()
        background_sessions.append(db)
        return db

    import backend.app.documents.service as service

    monkeypatch.setattr(service, "SessionLocal", background_session_factory)
    monkeypatch.setattr(service, "extract_text_from_file", lambda *args: (_ for _ in ()).throw(RuntimeError("secret provider detail")))
    service.run_document_job(document_id)

    db = session_factory()
    document = db.query(Document).filter_by(id=document_id).one()
    assert document.status == "failed"
    assert document.failure_reason == "Document processing failed. Please retry."
    assert "secret provider detail" not in document.failure_reason
    db.close()
    assert len(background_sessions) == 1
    assert background_sessions[0].was_closed


def test_verified_embedding_path_remains_isolated_and_uses_fixed_768d_model(monkeypatch):
    import backend.app.documents.service as service

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "unit-test-key")
    calls = []

    def fake_embed_content(**kwargs):
        calls.append(kwargs)
        return {"embedding": [[0.25] * 768]}

    monkeypatch.setattr(service.genai, "embed_content", fake_embed_content)
    result = service.get_embeddings_for_texts(["source text"], is_query=True)

    assert len(result) == 1 and len(result[0]) == 768
    assert calls[0]["model"] == "models/gemini-embedding-001"
    assert calls[0]["task_type"] == "retrieval_query"
    assert calls[0]["output_dimensionality"] == 768


def test_retry_schedules_failed_document_and_preserves_ownership(local_app, monkeypatch):
    client, session_factory, _, _ = local_app
    owned_document_id = seed_document(session_factory)
    other_document_id = seed_document(session_factory, owner_id="another-user")
    scheduled = []
    import backend.app.documents.router as router

    monkeypatch.setattr(router, "run_document_job", lambda document_id: scheduled.append(document_id))
    response = client.post(f"/documents/{owned_document_id}/retry", headers=AUTH_HEADERS)

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert response.json()["retry_count"] == 1
    assert scheduled == [owned_document_id]
    assert client.post(f"/documents/{other_document_id}/retry", headers=AUTH_HEADERS).status_code == 404
    assert scheduled == [owned_document_id]


def test_retry_rejects_documents_not_in_failed_state(local_app, monkeypatch):
    client, session_factory, _, _ = local_app
    document_id = seed_document(session_factory, status_value="completed")
    scheduled = []
    import backend.app.documents.router as router

    monkeypatch.setattr(router, "run_document_job", lambda value: scheduled.append(value))
    response = client.post(f"/documents/{document_id}/retry", headers=AUTH_HEADERS)

    assert response.status_code == 409
    assert scheduled == []


def test_delete_document_success_and_cascades(local_app):
    client, session_factory, _, upload_dir = local_app
    test_file = upload_dir / "test_del.pdf"
    test_file.write_text("dummy content")

    document_id = seed_document(session_factory, storage_path=str(test_file))
    
    # Add a chunk for this document
    db = session_factory()
    chunk = Chunk(
        id="chunk-to-delete",
        document_id=document_id,
        text="test chunk text",
        embedding=[0.0] * 768,
        metadata_json={}
    )
    db.add(chunk)
    db.commit()
    db.close()

    # Delete the document
    response = client.delete(f"/documents/{document_id}", headers=AUTH_HEADERS)
    assert response.status_code == 204
    assert not test_file.exists()

    # Verify document and chunk are deleted from DB
    db_check = session_factory()
    assert db_check.query(Document).filter_by(id=document_id).first() is None
    assert db_check.query(Chunk).filter_by(id="chunk-to-delete").first() is None
    db_check.close()


def test_delete_document_not_found_or_other_user(local_app):
    client, session_factory, _, _ = local_app
    other_doc_id = seed_document(session_factory, owner_id="another-user")

    assert client.delete("/documents/non-existent-id", headers=AUTH_HEADERS).status_code == 404
    assert client.delete(f"/documents/{other_doc_id}", headers=AUTH_HEADERS).status_code == 404
