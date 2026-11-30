import os
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from google.genai import errors

from app.ai_provider import GeminiProvider, ProviderError, SyntheticText
from app.settings import Settings


@pytest.fixture
def provider():
    instance = GeminiProvider(Settings(postgres_password="fixture", gemini_api_key="fixture"))
    try:
        yield instance
    finally:
        instance.close()


def test_embedding_formats_and_normalizes(provider, monkeypatch):
    call = Mock(return_value=SimpleNamespace(embeddings=[SimpleNamespace(values=[2.0] + [0.0] * 767)]))
    monkeypatch.setattr(provider.client.models, "embed_content", call)
    assert provider.embed(SyntheticText("VPN is slow"), monotonic() + 2)[0] == 1
    assert call.call_args.kwargs["contents"] == "task: search result | query: VPN is slow"
    provider.embed(SyntheticText("VPN is slow"), monotonic() + 2, title="Client")
    assert call.call_args.kwargs["contents"] == "title: Client | text: VPN is slow"
    assert call.call_args.kwargs["config"].output_dimensionality == 768


@pytest.mark.parametrize(("error", "code"), [
    (httpx.ReadTimeout("sensitive diagnostic payload"), "timeout"),
    (httpx.ConnectError("sensitive diagnostic payload"), "unavailable"),
    (errors.ClientError(429, {"error": {"message": "sensitive diagnostic payload"}}), "quota"),
])
def test_transient_attempts_are_bounded(provider, monkeypatch, caplog, error, code):
    call = Mock(side_effect=error)
    monkeypatch.setattr(provider.client.models, "generate_content", call)
    with caplog.at_level("INFO"), pytest.raises(ProviderError, match=code):
        provider.decide(SyntheticText("Fictional laptop"), monotonic() + 2)
    assert call.call_count == 2
    assert "sensitive diagnostic payload" not in caplog.text


def test_malformed_output_is_not_retried(provider, monkeypatch):
    call = Mock(return_value=SimpleNamespace(text='{"action":"resolve"}'))
    monkeypatch.setattr(provider.client.models, "generate_content", call)
    with pytest.raises(ProviderError, match="malformed"):
        provider.decide(SyntheticText("Unknown fictional application"), monotonic() + 2)
    assert call.call_count == 1


def test_deadline_and_sensitive_input(provider, monkeypatch):
    call = Mock()
    monkeypatch.setattr(provider.client.models, "generate_content", call)
    with pytest.raises(ProviderError, match="deadline"):
        provider.decide(SyntheticText("Fictional laptop"), monotonic() - 1)
    with pytest.raises(ProviderError, match="unsafe_input"):
        SyntheticText("password=fixture-secret")
    call.assert_not_called()


@pytest.mark.skipif(os.environ.get("RESOLVEAI_GEMINI_SMOKE") != "1", reason="Opt-in provider smoke")
def test_live_gemini():
    instance = GeminiProvider(Settings(postgres_password="unused"))
    try:
        decision = instance.decide(
            SyntheticText("Fictional Cedar Sketch is unsupported. The reporter already confirmed the app name and symptom. There are no approved sources and no remaining questions."),
            monotonic() + 21,
        )
        assert decision.action == "escalate"
    finally:
        instance.close()


@pytest.mark.skipif(os.environ.get("RESOLVEAI_GEMINI_SMOKE") != "1", reason="Opt-in provider smoke")
def test_live_gemini_embedding():
    instance = GeminiProvider(Settings(postgres_password="unused"))
    try:
        vector = instance.embed(SyntheticText("Fictional Cedar Sketch freezes"), monotonic() + 21)
        assert len(vector) == 768
        assert sum(value * value for value in vector) == pytest.approx(1)
    finally:
        instance.close()
