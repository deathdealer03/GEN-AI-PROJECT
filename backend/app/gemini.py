"""Shared client and safe error handling for Gemini text generation."""

from functools import lru_cache
from typing import Any

from google import genai
from google.genai import types

from backend.app.config import settings


def _pydantic_schema_to_gemini(schema: dict) -> dict:
    """Resolve Pydantic refs and remove fields unsupported by Gemini schemas."""
    definitions = schema.get("$defs", {})

    def convert(node: dict) -> dict:
        if "$ref" in node:
            ref_name = node["$ref"].split("/")[-1]
            return convert(definitions[ref_name])
        result: dict[str, Any] = {}
        for key in ("type", "format", "description", "enum", "required", "nullable"):
            if key in node:
                result[key] = node[key]
        if "properties" in node:
            result["properties"] = {
                name: convert(value) for name, value in node["properties"].items()
            }
        if "items" in node:
            result["items"] = convert(node["items"])
        return result

    return convert(schema)


@lru_cache(maxsize=4)
def _client_for_api_key(api_key: str):
    # Avoid the SDK's default automatic retries, especially for quota errors.
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def get_gemini_client():
    api_key = settings.GEMINI_API_KEY
    if not api_key or api_key == "your-gemini-api-key-here":
        raise RuntimeError("GEMINI_API_KEY is required for Gemini requests.")
    return _client_for_api_key(api_key)


def generate_json_content(
    *,
    model: str,
    contents: str,
    response_schema: Any = None,
    response_json_schema: dict | None = None,
):
    """Submit one JSON-mode request using the supported google-genai client."""
    if (response_schema is None) == (response_json_schema is None):
        raise ValueError("Provide exactly one of response_schema or response_json_schema.")

    config_args: dict[str, Any] = {"response_mime_type": "application/json"}
    if response_schema is not None:
        if hasattr(response_schema, "model_json_schema"):
            config_args["response_schema"] = _pydantic_schema_to_gemini(response_schema.model_json_schema())
        else:
            config_args["response_schema"] = response_schema
    else:
        config_args["response_json_schema"] = response_json_schema

    return get_gemini_client().models.generate_content(
        model=model,
        contents=contents,
        config=types.GenerateContentConfig(**config_args),
    )


def safe_gemini_error(exc: Exception) -> str:
    """Map SDK failures to client-safe messages without exposing provider details."""
    status_code = getattr(exc, "code", None)
    if not isinstance(status_code, int):
        response = getattr(exc, "response", None)
        status_code = getattr(response, "status_code", None)
    error_name = type(exc).__name__.lower()

    if status_code == 429 or "resourceexhausted" in error_name or "quota" in error_name:
        return "Gemini quota or rate limit reached. Please retry later."
    if status_code in {401, 403} or "unauthenticated" in error_name or "permissiondenied" in error_name:
        return "Gemini authentication failed. Check the server configuration."
    if status_code == 404 or "notfound" in error_name:
        return "The configured Gemini model was not found. Check GEMINI_GENERATION_MODEL."
    if (isinstance(status_code, int) and status_code >= 500) or "unavailable" in error_name:
        return "Gemini is temporarily unavailable. Please retry later."
    return "Gemini request failed. Please try again."
