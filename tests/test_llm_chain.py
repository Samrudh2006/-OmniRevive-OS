"""The open-weight fallback chain must answer in order and report who answered."""
import pytest

from backend.app.b2b import llm_chain


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


class FakeClient:
    """Stands in for httpx.Client and records the providers it was asked to call."""

    def __init__(self, behaviour, calls):
        self._behaviour = behaviour
        self._calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, headers=None, json=None, params=None):
        model = (json or {}).get("model")
        self._calls.append((url, model))
        result = self._behaviour(url, model)
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture()
def keys(monkeypatch):
    for provider in llm_chain.PROVIDERS:
        monkeypatch.delenv(provider.key_env, raising=False)
    for env in ("OPENROUTER_QWEN_MODEL", "GROQ_MODEL", "MISTRAL_MODEL",
                "OPENROUTER_GEMMA_MODEL", "OPENROUTER_NVIDIA_MODEL", "CEREBRAS_MODEL"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setattr(llm_chain, "LAST_ANSWER", None)
    return monkeypatch


def _install(monkeypatch, behaviour):
    calls = []
    monkeypatch.setattr(llm_chain.httpx, "Client", lambda timeout=None: FakeClient(behaviour, calls))
    return calls


def test_first_ready_provider_answers_and_is_named(keys):
    keys.setenv("GROQ_API_KEY", "test-groq-key")
    keys.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    calls = _install(keys, lambda url, model: FakeResponse(
        payload={"choices": [{"message": {"content": "  Mawa, payment clear ayyindi.  "}}]}
    ))

    result = llm_chain.answer("system", "hello")

    assert result.text == "Mawa, payment clear ayyindi."
    assert result.provider == "groq"
    assert result.model == "openai/gpt-oss-120b"
    assert result.answered_by_model is True
    assert calls and calls[0][1] == "openai/gpt-oss-120b"
    assert len(calls) == 1, "the chain must stop at the first answer"


def test_http_failure_falls_through_to_the_next_provider(keys):
    keys.setenv("GROQ_API_KEY", "test-groq-key")
    keys.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    calls = _install(keys, lambda url, model: (
        FakeResponse(status_code=429, payload={"error": {"message": "rate limit"}})
        if "groq.com" in url
        else FakeResponse(payload={"choices": [{"message": {"content": "Gemma answered."}}]})
    ))

    result = llm_chain.answer("system", "hello")

    assert result.provider == "openrouter_gemma"
    assert result.text == "Gemma answered."
    statuses = [a.status for a in result.attempts]
    assert statuses[0] == "http_429"
    assert statuses[-1] == "answered"
    assert len(calls) == 2


def test_providers_without_a_key_are_skipped_not_invented(keys):
    calls = _install(keys, lambda url, model: FakeResponse(
        payload={"choices": [{"message": {"content": "should not be reached"}}]}
    ))

    result = llm_chain.answer("system", "hello")

    assert calls == []
    assert result.text is None
    assert result.provider == "local"
    assert result.answered_by_model is False
    assert {a.status for a in result.attempts} <= {"no_key", "not_configured"}


def test_qwen_slot_stays_off_until_a_model_is_named(keys):
    keys.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    keys.setenv("OPENROUTER_GEMMA_MODEL", "google/gemma-4-26b-a4b-it:free")
    calls = _install(keys, lambda url, model: FakeResponse(status_code=500, text="upstream down"))

    llm_chain.answer("system", "hello")
    qwen = next(a for a in llm_chain.LAST_ANSWER.attempts if a.provider == "openrouter_qwen")

    assert qwen.status == "not_configured"
    assert all("qwen" not in (model or "") for _url, model in calls)


def test_empty_completion_is_not_treated_as_an_answer(keys):
    keys.setenv("GROQ_API_KEY", "test-groq-key")
    keys.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    _install(keys, lambda url, model: (
        FakeResponse(payload={"choices": [{"message": {"content": "   "}}]})
        if "groq.com" in url
        else FakeResponse(payload={"choices": [{"message": {"content": "Second provider."}}]})
    ))

    result = llm_chain.answer("system", "hello")

    assert result.provider == "openrouter_gemma"
    assert result.attempts[0].status == "empty"


def test_chain_status_reports_presence_never_the_key(keys):
    keys.setenv("GROQ_API_KEY", "super-secret-value")
    status = llm_chain.chain_status()

    serialized = repr(status)
    assert "super-secret-value" not in serialized
    groq = next(e for e in status["chain"] if e["provider"] == "groq")
    assert groq["key_present"] is True
    assert groq["state"] == "ready"
    assert status["ready_providers"] == ["groq"]
    assert status["chain"][-1]["provider"] == "local"


def test_voice_turn_uses_the_chain_and_falls_back_to_local(keys, monkeypatch):
    from backend.app.b2b import voice_agent

    calls = _install(keys, lambda url, model: FakeResponse(
        payload={"choices": [{"message": {"content": "never reached"}}]}
    ))
    monkeypatch.delenv("OLLAMA_ENABLED", raising=False)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)

    assert voice_agent.query_external_llm_if_configured("hello", "inv_1", 1000.0) is None
    assert calls == []
    assert voice_agent.last_llm_answer()["answered_by"] == "local"

    keys.setenv("GROQ_API_KEY", "test-groq-key")
    _install(keys, lambda url, model: FakeResponse(
        payload={"choices": [{"message": {"content": "Groq answer."}}]}
    ))

    assert voice_agent.query_external_llm_if_configured("hello", "inv_1", 1000.0) == "Groq answer."
    assert voice_agent.last_llm_answer()["answered_by"] == "groq"


def test_switch_telemetry_is_not_stored_from_defaults():
    from fastapi.testclient import TestClient
    from backend.app.main import app

    client = TestClient(app)
    missing = client.post("/api/v1/telemetry/npci-switch/update", json={"bank_code": "HDFC", "state": "DEGRADED"})
    assert missing.status_code == 400
    assert "measured" in missing.text

    partial = client.post("/api/v1/telemetry/npci-switch/update",
                          json={"bank_code": "HDFC", "state": "DEGRADED", "success_rate_pct": 71.5})
    assert partial.status_code == 400
    assert "latency_ms" in partial.text

    measured = client.post("/api/v1/telemetry/npci-switch/update",
                           json={"bank_code": "HDFC", "state": "DEGRADED",
                                 "success_rate_pct": 71.5, "latency_ms": 912.0})
    assert measured.status_code == 200
    body = measured.json()["data"]
    assert body["success_rate_pct"] == 71.5
    assert body["avg_latency_ms"] == 912.0
