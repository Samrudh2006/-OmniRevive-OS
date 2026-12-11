"""Focused coverage tests for backend.app.b2b.voice_agent and backend.app.agency_swarm."""

import os

os.environ.setdefault("OMNIREVIVE_DISABLE_DAEMONS", "1")

import threading
import time
import uuid

import httpx
import pytest

from backend.app import agency_swarm
from backend.app.b2b import voice_agent
from backend.app.b2b.state_machine import b2b_fsm
from backend.app.b2b.voice_agent import (
    B2BVoiceDialogueEngine,
    VoiceDialogueResponse,
    VoiceDialogueTurnRequest,
    detect_customer_language,
    detect_recommended_voice,
    extract_partial_split,
    extract_ptp_date_and_epoch,
    query_external_llm_if_configured,
    synthesize_rich_conversational_turn,
    try_query_local_ollama,
)


def _uid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        return self._payload


def _install_mock_httpx(monkeypatch, handler):
    """Replaces httpx.Client with a deterministic in-process fake."""

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            self.kwargs = kwargs

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def post(self, url, **kwargs):
            return handler(url, **kwargs)

    monkeypatch.setattr(httpx, "Client", _FakeClient)


@pytest.fixture
def offline_httpx(monkeypatch):
    """Prevents live external HTTP calls during deterministic fallback tests."""

    def _fail(url, **kwargs):
        raise httpx.ConnectError("offline test mode")

    _install_mock_httpx(monkeypatch, _fail)
    for var in (
        "OLLAMA_ENABLED",
        "OLLAMA_HOST",
        "OLLAMA_MODEL",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)


# =============================================================================
# agency_swarm.py tests
# =============================================================================


def test_parse_agent_frontmatter_variants(tmp_path, monkeypatch):
    monkeypatch.setattr(agency_swarm, "UPSTREAM_DIR", str(tmp_path))

    eng_dir = tmp_path / "engineering"
    eng_dir.mkdir()
    agent_md = eng_dir / "backend-architect.md"
    agent_md.write_text(
        "---\n"
        "name: Backend Architect\n"
        "description: Designs resilient fintech APIs\n"
        "color: #10b981\n"
        "emoji: 🛡️\n"
        "vibe: High-Reliability Systems\n"
        "---\n\n# Body\n",
        encoding="utf-8",
    )

    parsed = agency_swarm.parse_agent_frontmatter(str(agent_md))
    assert parsed is not None
    assert parsed["name"] == "Backend Architect"
    assert parsed["description"] == "Designs resilient fintech APIs"
    assert parsed["division"] == "engineering"
    assert parsed["color"] == "#10b981"
    assert parsed["emoji"] == "🛡️"
    assert parsed["vibe"] == "High-Reliability Systems"
    assert parsed["id"].startswith("ag_")

    plain_md = tmp_path / "solo-helper.md"
    plain_md.write_text("# Plain Markdown Agent\nNo frontmatter here.", encoding="utf-8")
    parsed_plain = agency_swarm.parse_agent_frontmatter(str(plain_md))
    assert parsed_plain is not None
    assert parsed_plain["name"] == "Solo Helper"
    assert parsed_plain["division"] == "general"

    assert agency_swarm.parse_agent_frontmatter(str(tmp_path / "does-not-exist.md")) is None


def test_load_all_agency_agents_upstream_and_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(agency_swarm, "UPSTREAM_DIR", str(tmp_path))

    # Ignored metadata files only -> falls back to synthetic 232 agents
    (tmp_path / "README.md").write_text("# Readme", encoding="utf-8")
    (tmp_path / "LICENSE.md").write_text("# License", encoding="utf-8")
    (tmp_path / "SECURITY.md").write_text("# Security", encoding="utf-8")
    (tmp_path / "CONTRIBUTING.md").write_text("# Contributing", encoding="utf-8")

    fallback_agents = agency_swarm.load_all_agency_agents()
    assert len(fallback_agents) == 232
    assert fallback_agents[0]["id"].startswith("ag_synth_")

    # Add real agent + one whose parser returns None
    sec_dir = tmp_path / "security"
    sec_dir.mkdir()
    real_file = sec_dir / "cedar-auditor.md"
    real_file.write_text("---\nname: Cedar Auditor\n---\n", encoding="utf-8")
    broken_file = sec_dir / "broken-agent.md"
    broken_file.write_text("---\nname: Broken\n---\n", encoding="utf-8")

    orig_parse = agency_swarm.parse_agent_frontmatter

    def _selective_parse(fpath: str):
        if fpath.endswith("broken-agent.md"):
            return None
        return orig_parse(fpath)

    monkeypatch.setattr(agency_swarm, "parse_agent_frontmatter", _selective_parse)
    loaded = agency_swarm.load_all_agency_agents()
    assert len(loaded) == 1
    assert loaded[0]["name"] == "Cedar Auditor"
    assert loaded[0]["division"] == "security"

    # Non-existent directory also triggers synthetic fallback
    monkeypatch.setattr(agency_swarm, "UPSTREAM_DIR", str(tmp_path / "missing_dir"))
    assert len(agency_swarm.load_all_agency_agents()) == 232


def test_execute_agency_cycle_and_status_snapshot():
    orig_cycles = agency_swarm.agency_state["total_cycles_executed"]
    orig_evals = agency_swarm.agency_state["total_evaluations"]
    orig_events = list(agency_swarm.agency_state["recent_agent_events"])
    orig_last_cycle = agency_swarm.agency_state["last_cycle_time"]
    orig_running = agency_swarm.agency_state["is_running"]
    orig_agent_counts = {a["id"]: (a["evaluations_count"], a["last_active"]) for a in agency_swarm.REGISTERED_AGENTS}

    try:
        # Run 13 cycles (5 events/cycle = 65 > 60 cap) to cover ring-buffer trimming
        result = None
        for _ in range(13):
            result = agency_swarm.execute_agency_cycle()

        assert result is not None
        assert result["status"] == "HEALTHY"
        assert result["cycle_number"] == orig_cycles + 13
        assert result["total_agents_run"] == len(agency_swarm.REGISTERED_AGENTS)
        assert len(agency_swarm.agency_state["recent_agent_events"]) == 60

        status = agency_swarm.get_agency_swarm_status()
        assert status["total_agents"] == len(agency_swarm.REGISTERED_AGENTS)
        assert status["total_divisions"] == len(agency_swarm.DIVISION_BREAKDOWN)
        assert status["total_cycles_executed"] == orig_cycles + 13
        assert len(status["recent_agent_events"]) == 12
        assert status["divisions"]
    finally:
        with agency_swarm.agency_state["lock"]:
            agency_swarm.agency_state["total_cycles_executed"] = orig_cycles
            agency_swarm.agency_state["total_evaluations"] = orig_evals
            agency_swarm.agency_state["recent_agent_events"] = orig_events
            agency_swarm.agency_state["last_cycle_time"] = orig_last_cycle
            agency_swarm.agency_state["is_running"] = orig_running
            for a in agency_swarm.REGISTERED_AGENTS:
                cnt, ts = orig_agent_counts[a["id"]]
                a["evaluations_count"] = cnt
                a["last_active"] = ts


def test_continuous_agency_loop_exception_recovery(monkeypatch):
    calls = {"cycle": 0, "sleeps": []}

    def _fake_cycle():
        calls["cycle"] += 1
        if calls["cycle"] == 2:
            raise RuntimeError("simulated transient cycle error")
        return {"cycle_number": calls["cycle"], "status": "HEALTHY"}

    def _fake_sleep(seconds: float):
        calls["sleeps"].append(seconds)
        if len(calls["sleeps"]) >= 2:
            agency_swarm.stop_continuous_agency_swarm()

    monkeypatch.setattr(agency_swarm, "execute_agency_cycle", _fake_cycle)
    monkeypatch.setattr(agency_swarm.time, "sleep", _fake_sleep)
    agency_swarm.agency_state["is_running"] = False

    agency_swarm._continuous_agency_loop()
    assert calls["cycle"] == 2
    assert calls["sleeps"] == [1.2, 2.0]
    assert agency_swarm.agency_state["is_running"] is False


def test_start_and_stop_continuous_agency_swarm(monkeypatch):
    started_event = threading.Event()
    spawned_threads = []
    real_thread_cls = threading.Thread

    def _fast_loop():
        agency_swarm.agency_state["is_running"] = True
        started_event.set()
        while agency_swarm.agency_state["is_running"]:
            time.sleep(0.005)

    def _tracking_thread(*args, **kwargs):
        t = real_thread_cls(*args, **kwargs)
        spawned_threads.append(t)
        return t

    monkeypatch.setattr(agency_swarm, "_continuous_agency_loop", _fast_loop)
    monkeypatch.setattr(agency_swarm.threading, "Thread", _tracking_thread)
    agency_swarm.agency_state["is_running"] = False

    try:
        agency_swarm.start_continuous_agency_swarm()
        assert started_event.wait(timeout=2.0)
        assert len(spawned_threads) == 1
        # Calling again while already running must be a no-op
        agency_swarm.start_continuous_agency_swarm()
        assert len(spawned_threads) == 1
    finally:
        agency_swarm.stop_continuous_agency_swarm()
        for t in spawned_threads:
            t.join(timeout=2.0)
        assert agency_swarm.agency_state["is_running"] is False


# =============================================================================
# voice_agent.py helper & model tests
# =============================================================================


@pytest.mark.parametrize(
    ("speech", "preferred_voice", "expected"),
    [
        ("Please check invoice", "te-IN-ShrutiNeural", "te-IN-ShrutiNeural"),
        ("Please check invoice", "hi-IN-SwaraNeural", "hi-IN-SwaraNeural"),
        ("Mawa bagunnava", "en-IN-NeerjaExpressiveNeural", "en-IN-NeerjaExpressiveNeural"),
        ("Namaskaram andi", "en-IN-PrabhatNeural", "en-IN-NeerjaExpressiveNeural"),
        ("నమస్కారం అండి", None, "te-IN-ShrutiNeural"),
        ("Mawa repu kadathanu", "auto", "te-IN-ShrutiNeural"),
        ("नमस्ते सर", None, "hi-IN-SwaraNeural"),
        ("Aap kaise ho shukriya", "custom-unknown", "hi-IN-SwaraNeural"),
        ("Checking invoice status", None, "en-IN-NeerjaExpressiveNeural"),
    ],
)
def test_language_and_voice_detection_matrix(speech, preferred_voice, expected):
    lang = detect_customer_language(speech, preferred_voice)
    expected_lang = (
        "telugu" if "te-IN" in expected else ("hindi" if "hi-IN" in expected else "english")
    )
    assert lang == expected_lang

    if preferred_voice in (None, "auto"):
        assert detect_recommended_voice(speech) == expected
    assert detect_recommended_voice("Hello", "Mawa namaskaram") == "te-IN-ShrutiNeural"
    assert detect_recommended_voice("Hello", "नमस्ते") == "hi-IN-SwaraNeural"
    assert detect_recommended_voice("Hello", "Aap kaise ho") == "hi-IN-SwaraNeural"


def test_voice_dialogue_response_auto_enrichment():
    resp = VoiceDialogueResponse(
        call_session_id="call_enrich_1",
        agent_speech_response="Namaste mawa bagunnava",
        intent_detected="CASUAL",
        action_taken="TEST",
        dispatched_whatsapp_recipient="+919876543210",
        active_stt_model="openai/whisper-large-v3-turbo",
        active_tts_model="k2-fsa/OmniVoice",
    )
    assert resp.recommended_voice == "te-IN-ShrutiNeural"
    assert resp.whatsapp_upi_intent_url and resp.whatsapp_upi_intent_url.startswith("upi://pay?")
    assert resp.acoustic_telemetry["stt_integrated"] is False
    assert resp.acoustic_telemetry["tts_integrated"] is False
    assert resp.acoustic_telemetry["turn_processing_ms"] is None  # nothing measured on this construction path
    assert "stt_latency_ms" not in resp.acoustic_telemetry

    resp_other = VoiceDialogueResponse(
        call_session_id="call_enrich_2",
        agent_speech_response="Hello sir",
        intent_detected="CASUAL",
        action_taken="TEST",
        active_stt_model="openai/whisper-large-v3",
        active_tts_model="kenpath/svara-tts-v1",
    )
    assert resp_other.acoustic_telemetry["stt_integrated"] is False
    assert resp_other.acoustic_telemetry["pipeline_mode"] == "text_turn"


@pytest.mark.parametrize(
    ("speech", "expected_label"),
    [
        ("I will pay on Friday", "Friday 11:00 AM IST"),
        ("Somvar ko clear kar denge", "Monday 11:00 AM IST"),
        ("Mangalvar confirm hai", "Tuesday 11:00 AM IST"),
        ("Payment by Wednesday", "Wednesday 11:00 AM IST"),
        ("Guruvar ko bhej denge", "Thursday 11:00 AM IST"),
        ("Kal subah clear hoga", "Tomorrow 11:00 AM IST"),
        ("Parson subah pakka", "Day After Tomorrow 11:00 AM IST"),
        ("Agle hafte transfer hoga", "Next Week Monday 11:00 AM IST"),
        ("Mahine ke aakhri tak done", "Month-End 5:00 PM IST"),
        ("Soon when funds arrive", "Friday 11:00 AM IST"),
    ],
)
def test_extract_ptp_date_and_epoch_all_branches(speech, expected_label):
    label, epoch = extract_ptp_date_and_epoch(speech)
    assert label == expected_label
    assert epoch > time.time()


def test_extract_partial_split_all_branches():
    assert extract_partial_split("Pay 30% today", 10000.0) == (3000.0, 7000.0)
    assert extract_partial_split("Pay 25k now", 85000.0) == (25000.0, 60000.0)
    assert extract_partial_split("Pay 40,000 today", 85000.0) == (40000.0, 45000.0)
    # Out-of-bounds k / numeric values fall through to 50/50 split
    assert extract_partial_split("Pay 95k now", 85000.0) == (42500.0, 42500.0)
    assert extract_partial_split("Pay 99000 today", 85000.0) == (42500.0, 42500.0)
    assert extract_partial_split("Split into two parts", 85000.0) == (42500.0, 42500.0)


# =============================================================================
# External LLM query branches (mocked httpx.Client)
# =============================================================================


def test_query_external_llm_providers_and_fallbacks(monkeypatch):
    for var in ("OLLAMA_ENABLED", "OLLAMA_HOST", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    # 1. Ollama success
    monkeypatch.setenv("OLLAMA_ENABLED", "1")
    _install_mock_httpx(
        monkeypatch,
        lambda url, **kw: _FakeResponse(200, {"response": "Ollama dynamic reply ready."}),
    )
    assert try_query_local_ollama("Hello", "inv_1", 1000.0) == "Ollama dynamic reply ready."

    # Ollama exception + Gemini success
    monkeypatch.setenv("GEMINI_API_KEY", "gem-test-key")

    def _gemini_handler(url, **kw):
        if "11434" in url:
            raise RuntimeError("ollama down")
        if "generativelanguage" in url:
            return _FakeResponse(
                200,
                {"candidates": [{"content": {"parts": [{"text": "  Gemini reply!  "}]}}]},
            )
        return _FakeResponse(500, {})

    _install_mock_httpx(monkeypatch, _gemini_handler)
    assert query_external_llm_if_configured("Hi", "inv_1", 1000.0) == "Gemini reply!"

    # Gemini empty candidates + Groq success
    monkeypatch.setenv("GROQ_API_KEY", "groq-test-key")

    def _groq_handler(url, **kw):
        if "11434" in url:
            return _FakeResponse(200, {"response": "ok"})  # too short (<=5)
        if "generativelanguage" in url:
            return _FakeResponse(200, {"candidates": []})
        if "groq.com" in url:
            return _FakeResponse(200, {"choices": [{"message": {"content": " Groq reply! "}}]})
        return _FakeResponse(500, {})

    _install_mock_httpx(monkeypatch, _groq_handler)
    assert query_external_llm_if_configured("Hi", "inv_1", 1000.0) == "Groq reply!"

    # Groq exception + OpenRouter with key success
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test-key")

    def _openrouter_handler(url, **kw):
        if "11434" in url:
            return _FakeResponse(500, {})
        if "generativelanguage" in url:
            raise RuntimeError("gemini error")
        if "groq.com" in url:
            raise RuntimeError("groq error")
        if "openrouter.ai" in url:
            assert kw["headers"]["Authorization"] == "Bearer or-test-key"
            return _FakeResponse(200, {"choices": [{"message": {"content": "OpenRouter reply!"}}]})
        return _FakeResponse(404, {})

    _install_mock_httpx(monkeypatch, _openrouter_handler)
    assert query_external_llm_if_configured("Hi", "inv_1", 1000.0) == "OpenRouter reply!"

    # OpenRouter failure returns None
    _install_mock_httpx(monkeypatch, lambda url, **kw: _FakeResponse(503, {}))
    assert query_external_llm_if_configured("Hi", "inv_1", 1000.0) is None

    def _raise_all(url, **kw):
        raise RuntimeError("network unreachable")

    _install_mock_httpx(monkeypatch, _raise_all)
    assert query_external_llm_if_configured("Hi", "inv_1", 1000.0) is None


# =============================================================================
# synthesize_rich_conversational_turn matrix
# =============================================================================


def test_synthesize_rich_conversational_turn_llm_override(monkeypatch):
    monkeypatch.setattr(voice_agent, "query_external_llm_if_configured", lambda *a, **kw: "Live LLM response.")
    text, intent = synthesize_rich_conversational_turn("Anything", "inv_llm", 50000.0, lang="english")
    assert text == "Live LLM response."
    assert intent == "LLM_DYNAMIC_CONVERSATION"


@pytest.mark.parametrize(
    ("speech", "lang", "expected_intent"),
    [
        # 1. Meta-script correction
        ("Why these many prebuilt script replies mawa?", "telugu", "META_SCRIPT_CORRECTION"),
        ("Prebuilt script mat bolo robot jaisa", "hindi", "META_SCRIPT_CORRECTION"),
        ("Why these many scripted answers?", "english", "META_SCRIPT_CORRECTION"),
        # 2. Telugu conversational sub-branches
        ("nuvvu evaru cheppu?", "telugu", "TELUGU_IDENTITY_INQUIRY"),
        ("ela unnav?", "telugu", "CASUAL_WELL_BEING"),
        ("enti sangathi?", "telugu", "TELUGU_CASUAL_BANTER"),
        ("repu dabbulu kadathanu", "telugu", "PROMISE_TO_PAY_COMMITMENT"),
        ("dabbu ledu ippudu kudaradu", "telugu", "PARTIAL_PAYMENT_SPLIT"),
        ("koddiga tagginchandi discount", "telugu", "DISCOUNT_NEGOTIATION"),
        ("telugu lo matladandi", "telugu", "TELUGU_CONVERSATION"),
        # 4. Jokes
        ("Ek chutkula sunao", "hindi", "CASUAL_HUMOR"),
        ("Tell me a funny joke", "english", "CASUAL_HUMOR"),
        # 5. Identity
        ("Aap kaun ho?", "hindi", "AGENT_IDENTITY_INQUIRY"),
        ("Who made you?", "english", "AGENT_IDENTITY_INQUIRY"),
        # 6. Well-being & greetings
        ("Kaisi ho aap?", "hindi", "CASUAL_WELL_BEING"),
        ("How are you doing?", "english", "CASUAL_WELL_BEING"),
        ("Namaste ji", "hindi", "CASUAL_GREETING"),
        ("Good morning", "english", "CASUAL_GREETING"),
        # 7. Emotions
        ("Main thak gaya hoon", "hindi", "CASUAL_EMPATHY"),
        ("I am tired today", "english", "CASUAL_EMPATHY"),
        ("Aaj bahut pareshan hoon", "hindi", "CASUAL_EMPATHY"),
        ("I am sad and upset", "english", "CASUAL_EMPATHY"),
        ("Main bahut khush hoon", "hindi", "CASUAL_EMPATHY"),
        ("I am happy with great news", "english", "CASUAL_EMPATHY"),
        # 8. AI curiosity
        ("Aapki shadi kab hogi?", "hindi", "CASUAL_WIT"),
        ("Are you single?", "english", "CASUAL_WIT"),
        ("Kya aapne khana khaya?", "hindi", "CASUAL_WIT"),
        ("What do you eat?", "english", "CASUAL_WIT"),
        ("Kya aap robot ya insaan hain?", "hindi", "AI_NATURE_INQUIRY"),
        ("Are you an ai or human?", "english", "AI_NATURE_INQUIRY"),
        # 9. Gratitude
        ("Bahut shukriya aapka", "hindi", "CASUAL_GRATITUDE"),
        ("Thank you so much", "english", "CASUAL_GRATITUDE"),
        # 10. Weather
        ("Bahar mausam kaisa hai?", "hindi", "CASUAL_WEATHER"),
        ("How is the weather today?", "english", "CASUAL_WEATHER"),
        # 11. Platform & architecture
        ("Yeh website kya hai?", "hindi", "PLATFORM_EXPLANATION"),
        ("What is OmniRevive?", "english", "PLATFORM_EXPLANATION"),
        ("Fast loop kya hai?", "hindi", "FAST_LOOP_EXPLANATION"),
        ("What is fast loop?", "english", "FAST_LOOP_EXPLANATION"),
        ("Deep loop kya hai?", "hindi", "DEEP_LOOP_EXPLANATION"),
        ("What is deep loop?", "english", "DEEP_LOOP_EXPLANATION"),
        ("Weibull hazard rate kaise kaam karta hai?", "hindi", "WEIBULL_EXPLANATION"),
        ("Explain Weibull survival function", "english", "WEIBULL_EXPLANATION"),
        ("AWS Cedar policy kya hai?", "hindi", "CEDAR_EXPLANATION"),
        ("Explain Cedar zero trust", "english", "CEDAR_EXPLANATION"),
        ("NPCI switch radar kya hai?", "hindi", "NPCI_RADAR_EXPLANATION"),
        ("Explain NPCI circuit breaker", "english", "NPCI_RADAR_EXPLANATION"),
        ("CAS mutex idempotency kya hai?", "hindi", "CAS_MUTEX_EXPLANATION"),
        ("How does idempotency prevent double debit?", "english", "CAS_MUTEX_EXPLANATION"),
        # 12. Financial & payment queries
        ("Yeh invoice amount itna zyada kyun hai?", "hindi", "INVOICE_DETAILS_INQUIRY"),
        ("Why is the amount so high?", "english", "INVOICE_DETAILS_INQUIRY"),
        ("Kaise pay karu payment options kya hain?", "hindi", "PAYMENT_MODES_INQUIRY"),
        ("What payment options do you accept?", "english", "PAYMENT_MODES_INQUIRY"),
        ("Abhi paise nahi hain", "hindi", "PARTIAL_PAYMENT_SPLIT"),
        ("I have no money right now", "english", "PARTIAL_PAYMENT_SPLIT"),
        # 13. General knowledge
        ("Narendra Modi kaun hain?", "hindi", "GENERAL_KNOWLEDGE"),
        ("Who is the Prime Minister of India?", "english", "GENERAL_KNOWLEDGE"),
        ("India ki capital kya hai?", "hindi", "GENERAL_KNOWLEDGE"),
        ("What is the capital of France?", "english", "GENERAL_KNOWLEDGE"),
        ("Python programming kya hai?", "hindi", "GENERAL_KNOWLEDGE"),
        ("Explain Python programming", "english", "GENERAL_KNOWLEDGE"),
        ("UPI kya hota hai?", "hindi", "GENERAL_KNOWLEDGE"),
        ("What is UPI?", "english", "GENERAL_KNOWLEDGE"),
        # 14. Topic-aware open-ended fallbacks
        ("Bahut hot lag raha hai celsius mein", "hindi", "CONVERSATIONAL_RESPONSE"),
        ("Is it hot or cold in celsius?", "english", "CONVERSATIONAL_RESPONSE"),
        ("Abhi clock par time kya hua hai?", "hindi", "CONVERSATIONAL_RESPONSE"),
        ("What is the clock time today?", "english", "CONVERSATIONAL_RESPONSE"),
        ("Razorpay company kisne built ki?", "hindi", "CONVERSATIONAL_RESPONSE"),
        ("Who created Razorpay?", "english", "CONVERSATIONAL_RESPONSE"),
        ("Zara entertain kijiye", "hindi", "CONVERSATIONAL_RESPONSE"),
        ("Entertain us please", "english", "CONVERSATIONAL_RESPONSE"),
        ("Namaskar", "hindi", "CONVERSATIONAL_RESPONSE"),
        ("Hlo there", "english", "CONVERSATIONAL_RESPONSE"),
        ("Sab okay hai", "hindi", "CONVERSATIONAL_RESPONSE"),
        ("That sounds nice and okay", "english", "CONVERSATIONAL_RESPONSE"),
        ("Kubernetes ke baare mein bataiye", "hindi", "CONVERSATIONAL_RESPONSE"),
        ("Tell me about kubernetes", "english", "CONVERSATIONAL_RESPONSE"),
        ("why and how", "hindi", "CONVERSATIONAL_RESPONSE"),
        ("why and how", "english", "CONVERSATIONAL_RESPONSE"),
    ],
)
def test_synthesize_rich_conversational_turn_branches(offline_httpx, speech, lang, expected_intent):
    text, intent = synthesize_rich_conversational_turn(
        speech=speech,
        inv_id="inv_rich_cov",
        amt=85000.0,
        lang=lang,
    )
    assert text
    assert intent == expected_intent


# =============================================================================
# B2BVoiceDialogueEngine full trilingual & policy branch tests
# =============================================================================


def test_engine_empty_speech_fallback_uses_ai_voice_brain(offline_httpx, monkeypatch):
    inv_id = _uid("inv_empty_fallback")
    monkeypatch.setattr(voice_agent, "synthesize_rich_conversational_turn", lambda *a, **kw: ("", "EMPTY_TEST"))

    resp = B2BVoiceDialogueEngine.process_customer_turn(
        VoiceDialogueTurnRequest(
            call_session_id=_uid("call"),
            invoice_id=inv_id,
            customer_speech_text="Hello there",
            preferred_voice="te-IN-ShrutiNeural",
        )
    )
    assert resp.agent_speech_response
    assert resp.recommended_voice == "te-IN-ShrutiNeural"
    assert resp.intent_detected == "EMPTY_TEST"


def test_engine_trilingual_intent_routing_and_actions(offline_httpx):
    engine = B2BVoiceDialogueEngine()

    # 1. Commercial dispute escalation across Telugu, Hindi, English
    for speech, expected_voice in [
        ("Mawa idi fraud chesaru, lawyer tho matladathanu", "te-IN-ShrutiNeural"),
        ("Aap fraud kar rahe hain, hum court jayenge", "hi-IN-SwaraNeural"),
        ("This product is defective, I want a refund", "en-IN-NeerjaExpressiveNeural"),
    ]:
        res = engine.process_customer_turn(
            VoiceDialogueTurnRequest(
                call_session_id=_uid("call"),
                invoice_id=_uid("inv_disp"),
                customer_speech_text=speech,
            )
        )
        assert res.intent_detected == "COMMERCIAL_DISPUTE_ESCALATION"
        assert res.action_taken == "ESCALATE_TO_HUMAN_CFO"
        assert res.should_escalate_to_human is True
        assert res.fsm_current_state == "ESCALATED"
        assert res.recommended_voice == expected_voice

    # 2. UTR confirmation (explicit code + fallback generated code)
    for speech, expected_voice, expected_code in [
        ("Mawa NEFT UTR12345678 dabbulu pampanu", "te-IN-ShrutiNeural", "UTR12345678"),
        ("Aap ko bhej diya", "hi-IN-SwaraNeural", "UTR"),
        ("I have already paid", "en-IN-NeerjaExpressiveNeural", "UTR"),
    ]:
        res = engine.process_customer_turn(
            VoiceDialogueTurnRequest(
                call_session_id=_uid("call"),
                invoice_id=_uid("inv_utr"),
                customer_speech_text=speech,
            )
        )
        assert res.intent_detected == "UTR_SETTLEMENT_CONFIRMATION"
        assert res.action_taken == "RECORD_SETTLEMENT_REFERENCE"
        assert res.fsm_current_state == "PAYMENT_PENDING"
        assert res.recommended_voice == expected_voice
        assert expected_code in res.agent_speech_response

    # 3. Identity & Dunning context clarification
    for speech, expected_intent, expected_action, expected_voice in [
        ("Mawa nuvvu evaru?", "TELUGU_IDENTITY_INQUIRY", "CLARIFY_AGENT_IDENTITY", "te-IN-ShrutiNeural"),
        ("Aap kaun bol rahe hain?", "AGENT_IDENTITY_INQUIRY", "CLARIFY_AGENT_IDENTITY", "hi-IN-SwaraNeural"),
        ("Who are you calling from?", "AGENT_IDENTITY_INQUIRY", "CLARIFY_AGENT_IDENTITY", "en-IN-NeerjaExpressiveNeural"),
        ("Mawa enduku call chesaru?", "INVOICE_DETAILS_INQUIRY", "CLARIFY_COLLECTION_CONTEXT", "te-IN-ShrutiNeural"),
        ("Aap ne kiska bill bheja hai?", "INVOICE_DETAILS_INQUIRY", "CLARIFY_COLLECTION_CONTEXT", "hi-IN-SwaraNeural"),
        ("Tell me kis invoice is this", "INVOICE_DETAILS_INQUIRY", "CLARIFY_COLLECTION_CONTEXT", "en-IN-NeerjaExpressiveNeural"),
    ]:
        res = engine.process_customer_turn(
            VoiceDialogueTurnRequest(
                call_session_id=_uid("call"),
                invoice_id=_uid("inv_id"),
                customer_speech_text=speech,
            )
        )
        assert res.intent_detected == expected_intent
        assert res.action_taken == expected_action
        assert res.recommended_voice == expected_voice

    # 4. Discount negotiation across Telugu, Hindi, English
    for speech, expected_voice in [
        ("Mawa koddiga tagginchandi", "te-IN-ShrutiNeural"),
        ("Aap discount kam kar do", "hi-IN-SwaraNeural"),
        ("Please offer a prompt waiver or discount", "en-IN-NeerjaExpressiveNeural"),
    ]:
        res = engine.process_customer_turn(
            VoiceDialogueTurnRequest(
                call_session_id=_uid("call"),
                invoice_id=_uid("inv_disc"),
                customer_speech_text=speech,
                invoice_amount=85000.0,
            )
        )
        assert res.intent_detected == "DISCOUNT_NEGOTIATION"
        assert res.action_taken == "OFFER_COMPLIANT_PROMPT_DISCOUNT"
        assert res.recommended_voice == expected_voice

    # 5. Partial payment split (seed DISPUTE_DETECTED so turn 1 enters RESOLUTION_PROPOSED,
    # and subsequent turns cover the already-in-RESOLUTION_PROPOSED path)
    split_inv = _uid("inv_split")
    b2b_fsm.reset_state(split_inv, "OVERDUE")
    b2b_fsm.transition(split_inv, "CONTACT_PENDING", "VOICE_CALL_INITIATED")
    b2b_fsm.transition(split_inv, "CONTACTED", "CUSTOMER_ANSWERED_CALL")
    b2b_fsm.transition(split_inv, "DISPUTE_DETECTED", "CASHFLOW_SPLIT_REQUESTED")
    for speech, expected_voice in [
        ("Mawa konchem ippudu 25k pay chesthamu", "te-IN-ShrutiNeural"),
        ("Hum 50% partial denge", "hi-IN-SwaraNeural"),
        ("Can we split this into an installment plan?", "en-IN-NeerjaExpressiveNeural"),
    ]:
        res = engine.process_customer_turn(
            VoiceDialogueTurnRequest(
                call_session_id=_uid("call"),
                invoice_id=split_inv,
                customer_speech_text=speech,
                invoice_amount=85000.0,
            )
        )
        assert res.intent_detected == "PARTIAL_PAYMENT_SPLIT"
        assert res.action_taken == "SCHEDULE_PARTIAL_INSTALLMENTS"
        assert res.fsm_current_state == "RESOLUTION_PROPOSED"
        assert res.recommended_voice == expected_voice

    # 6. Callback / busy
    for speech, expected_voice in [
        ("Mawa ippudu kudaradu, tharuvatha call cheyandi", "te-IN-ShrutiNeural"),
        ("Main driving kar raha hoon, baad mein call karo", "hi-IN-SwaraNeural"),
        ("I am busy in a meeting, call later", "en-IN-NeerjaExpressiveNeural"),
    ]:
        res = engine.process_customer_turn(
            VoiceDialogueTurnRequest(
                call_session_id=_uid("call"),
                invoice_id=_uid("inv_cb"),
                customer_speech_text=speech,
            )
        )
        assert res.intent_detected == "CALLBACK_REQUESTED"
        assert res.action_taken == "SCHEDULE_CALL_SUPPRESSION"
        assert res.recommended_voice == expected_voice

    # 7. WhatsApp / Email link dispatch
    for speech, expected_voice in [
        ("Mawa whatsapp link pampandi", "te-IN-ShrutiNeural"),
        ("Aap whatsapp par link bhej dijiye", "hi-IN-SwaraNeural"),
        ("Please send the payment link via whatsapp and email", "en-IN-NeerjaExpressiveNeural"),
    ]:
        res = engine.process_customer_turn(
            VoiceDialogueTurnRequest(
                call_session_id=_uid("call"),
                invoice_id=_uid("inv_wa"),
                customer_speech_text=speech,
                customer_phone="+919876500001",
            )
        )
        assert res.intent_detected == "DISPATCH_PAYMENT_LINK"
        assert res.action_taken == "DISPATCH_WHATSAPP_UPI_LINK"
        assert res.dispatch_id is not None
        assert res.dispatched_email_recipient == "finance@acmepvt.com"
        assert res.dispatched_whatsapp_recipient == "+919876500001"
        assert res.whatsapp_upi_intent_url is not None
        assert res.recommended_voice == expected_voice

    # 8. TDS adjustment across Telugu, Hindi, English
    for speech, expected_voice, expected_net in [
        ("Mawa memu 2% TDS deduct chesthamu", "te-IN-ShrutiNeural", "98000.0"),
        ("Hum 10% TDS kaat kar denge", "hi-IN-SwaraNeural", "90000.0"),
        ("We will apply TDS deduction on this invoice", "en-IN-NeerjaExpressiveNeural", "90000.0"),
    ]:
        res = engine.process_customer_turn(
            VoiceDialogueTurnRequest(
                call_session_id=_uid("call"),
                invoice_id=_uid("inv_tds"),
                customer_speech_text=speech,
                invoice_amount=100000.0,
            )
        )
        assert res.intent_detected == "TDS_DEDUCTION_DISPUTE"
        assert res.action_taken == "MUTATE_INVOICE_TDS_ADJUSTMENT"
        assert res.invoice_mutated is True
        assert res.mutation_proposal is not None
        assert res.mutation_proposal.new_value == expected_net
        assert res.recommended_voice == expected_voice


def test_engine_ptp_and_gst_cedar_paths(offline_httpx):
    engine = B2BVoiceDialogueEngine()

    # 1. PTP Cedar ALLOW across Telugu, Hindi, English
    for speech, expected_voice in [
        ("Mawa nenu repu kadathanu", "te-IN-ShrutiNeural"),
        ("Haanji hum somvar ko payment kar denge", "hi-IN-SwaraNeural"),
        ("We will pay on Wednesday", "en-IN-NeerjaExpressiveNeural"),
    ]:
        res = engine.process_customer_turn(
            VoiceDialogueTurnRequest(
                call_session_id=_uid("call"),
                invoice_id=_uid("inv_ptp_ok"),
                customer_speech_text=speech,
                invoice_amount=85000.0,
            )
        )
        assert res.intent_detected == "PROMISE_TO_PAY_COMMITMENT"
        assert res.action_taken == "REGISTER_PTP_LOCK"
        assert res.ptp_created is True
        assert res.ptp_details is not None
        assert res.fsm_current_state == "PTP_REGISTERED"
        assert res.recommended_voice == expected_voice

    # 2. PTP Cedar DENY (above INR 5,00,000 threshold)
    res_ptp_deny = engine.process_customer_turn(
        VoiceDialogueTurnRequest(
            call_session_id=_uid("call"),
            invoice_id=_uid("inv_ptp_deny"),
            customer_speech_text="We will pay on Friday",
            invoice_amount=750000.0,
        )
    )
    assert res_ptp_deny.intent_detected == "PROMISE_TO_PAY_COMMITMENT"
    assert res_ptp_deny.action_taken == "ESCALATE_HUMAN"
    assert res_ptp_deny.should_escalate_to_human is True
    assert res_ptp_deny.ptp_created is False
    assert res_ptp_deny.fsm_current_state == "ESCALATED"
    assert res_ptp_deny.cedar_evaluation["decision"] == "DENY"

    # 3. GST mutation across Telugu, Hindi, English + Cedar DENY threshold check
    for speech, expected_voice, expected_gstin in [
        ("Mawa invoice lo GSTIN 29AABCU9603R1Z2 update cheyandi", "te-IN-ShrutiNeural", "29AABCU9603R1Z2"),
        ("Aap invoice par GSTIN 29AABCU9603R1Z2 update kijiye", "hi-IN-SwaraNeural", "29AABCU9603R1Z2"),
        ("Please update our tax number on the invoice", "en-IN-NeerjaExpressiveNeural", "29AABCU9603R1Z2"),
    ]:
        res_gst_ok = engine.process_customer_turn(
            VoiceDialogueTurnRequest(
                call_session_id=_uid("call"),
                invoice_id=_uid("inv_gst_ok"),
                customer_speech_text=speech,
                invoice_amount=85000.0,
            )
        )
        assert res_gst_ok.intent_detected == "GST_DISPUTE_RESOLUTION"
        assert res_gst_ok.action_taken == "MUTATE_RAZORPAY_INVOICE"
        assert res_gst_ok.invoice_mutated is True
        assert res_gst_ok.mutation_proposal.new_value == expected_gstin
        assert res_gst_ok.recommended_voice == expected_voice

    res_gst_deny = engine.process_customer_turn(
        VoiceDialogueTurnRequest(
            call_session_id=_uid("call"),
            invoice_id=_uid("inv_gst_deny"),
            customer_speech_text="Please update GSTIN 29AABCU9603R1Z2",
            invoice_amount=750000.0,
        )
    )
    assert res_gst_deny.intent_detected == "GST_DISPUTE_RESOLUTION"
    assert res_gst_deny.action_taken == "ESCALATE_HUMAN"
    assert res_gst_deny.should_escalate_to_human is True
    assert res_gst_deny.invoice_mutated is False
    assert res_gst_deny.fsm_current_state == "ESCALATED"
    assert res_gst_deny.cedar_evaluation["decision"] == "DENY"

    # 4. Conversational fallback turn through full engine
    res_conv = engine.process_customer_turn(
        VoiceDialogueTurnRequest(
            call_session_id=_uid("call"),
            invoice_id=_uid("inv_conv"),
            customer_speech_text="What is OmniRevive?",
            invoice_amount=85000.0,
        )
    )
    assert res_conv.intent_detected == "PLATFORM_EXPLANATION"
    assert res_conv.action_taken == "EXECUTE_CONVERSATIONAL_TURN"
    assert res_conv.cedar_evaluation is not None
    assert res_conv.bedrock_inference is not None
