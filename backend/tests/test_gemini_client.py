from types import SimpleNamespace

import pytest

from backend.app.config import settings
from backend.app import gemini


class FakeModels:
    def __init__(self):
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text='{"answer":"ok"}')


class FakeClient:
    def __init__(self, *, api_key, http_options):
        self.models = FakeModels()
        self.api_key = api_key
        self.http_options = http_options


def test_generate_json_uses_new_sdk_config_and_disables_automatic_retries(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "unit-test-key")
    monkeypatch.setattr(gemini.genai, "Client", FakeClient)
    gemini._client_for_api_key.cache_clear()
    try:
        response = gemini.generate_json_content(
            model="gemini-3.8-flash",
            contents="Return JSON.",
            response_json_schema={"type": "object", "properties": {}, "required": []},
        )
        client = gemini.get_gemini_client()
        request = client.models.calls[0]
        assert response.text == '{"answer":"ok"}'
        assert request["model"] == "gemini-3.8-flash"
        assert request["contents"] == "Return JSON."
        assert request["config"].response_mime_type == "application/json"
        assert request["config"].response_json_schema == {"type": "object", "properties": {}, "required": []}
        assert client.http_options.retry_options.attempts == 1
    finally:
        gemini._client_for_api_key.cache_clear()


@pytest.mark.parametrize(("exc", "expected"), [
    (SimpleNamespace(code=429), "quota or rate limit"),
    (SimpleNamespace(code=401), "authentication failed"),
    (SimpleNamespace(code=404), "model was not found"),
    (SimpleNamespace(code=503), "temporarily unavailable"),
])
def test_provider_error_mapping_is_client_safe(exc, expected):
    assert expected in gemini.safe_gemini_error(exc)
    assert "unit-test-key" not in gemini.safe_gemini_error(exc)


def test_json_generation_requires_exactly_one_schema(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "unit-test-key")
    with pytest.raises(ValueError, match="exactly one"):
        gemini.generate_json_content(model="x", contents="y")
    with pytest.raises(ValueError, match="exactly one"):
        gemini.generate_json_content(
            model="x", contents="y", response_schema=dict, response_json_schema={}
        )
