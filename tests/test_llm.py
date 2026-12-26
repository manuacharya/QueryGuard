import json
from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors
from pydantic import ValidationError

from queryguard.llm import GeminiProvider, MockProvider, ProviderError, SQLDraft
from queryguard.schema import BusinessSchema, Relation

SCHEMA = BusinessSchema((Relation("orders", "table", (), (), ()),))
QUESTION = "Which customers placed more than five orders?"


def test_mock_is_deterministic_and_labeled():
    provider = MockProvider()
    first = provider.generate(QUESTION, SCHEMA)
    second = provider.generate(QUESTION.lower(), SCHEMA)
    assert first.draft == second.draft
    assert first.provider == "mock"
    assert "HAVING COUNT(*) > 5" in first.draft.sql
    assert not first.draft.clarification_required
    assert provider.generate(
        "Which categories had declining sales?", SCHEMA
    ).draft.clarification_required
    assert provider.generate("What is next week's weather?", SCHEMA).draft.clarification_required


def test_rejects_inconsistent_structured_draft():
    with pytest.raises(ValidationError):
        SQLDraft(
            sql="SELECT 1", intent="Clarify", tables=[], assumptions=[], clarification_required=True
        )


def test_gemini_structured_request_and_usage(monkeypatch):
    payload = MockProvider().generate(QUESTION, SCHEMA).draft.model_dump_json()

    def generate_content(*, model, contents, config):
        assert model == "test-model"
        assert json.loads(contents)["prior_error_category"] == "unknown_column"
        assert config.response_mime_type == "application/json"
        assert config.response_json_schema["properties"]["sql"]
        return SimpleNamespace(text=payload, usage_metadata=SimpleNamespace(total_token_count=42))

    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr("queryguard.llm.gemini_client", lambda: client)
    generation = GeminiProvider().generate(QUESTION, SCHEMA, "unknown_column")
    assert generation.provider == "gemini"
    assert generation.total_tokens == 42
    assert generation.draft.tables == ["orders"]


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (errors.ClientError(429, {"error": {"message": "raw server error"}}), "provider_quota"),
        (httpx.ReadTimeout("raw server error"), "provider_unavailable"),
    ],
)
def test_provider_errors_are_sanitized(monkeypatch, error, code):
    def generate_content(**kwargs):
        raise error

    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr("queryguard.llm.gemini_client", lambda: client)
    with pytest.raises(ProviderError) as exc:
        GeminiProvider().generate(QUESTION, SCHEMA)
    assert exc.value.code == code
    assert "raw server error" not in str(exc.value)
