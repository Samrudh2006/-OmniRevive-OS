"""
OmniRevive-OS :: VoxCPM Spoken Epistemics & Frame Metadata Test Suite
=====================================================================
Tests epistemic stance transitions, sine-carrier frame metadata, the barge-in
state transition, and the FastAPI route payloads. The routes publish no audio
and no acoustic latency, so these tests pin what they do publish.
"""

import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.b2b.voxcpm_streaming_engine import (
    EpistemicStateTracker,
    VoxCPMStreamingEngine,
    voxcpm_engine,
    EPISTEMIC_BACKCHANNELS
)

client = TestClient(app)

def test_epistemic_state_transitions():
    """Verify epistemic state tracker handles hesitation, resistance, and cooperation."""
    tracker = EpistemicStateTracker()
    assert tracker.customer_epistemic_stance == "NEUTRAL_INQUIRING"

    # 1. Uncertainty trigger
    res = tracker.update_epistemic_state("emo sir naku theliyadu konchem time ivvandi", acoustic_pause_ms=900.0)
    assert res["epistemic_stance"] == "UNCERTAIN_HESITANT"
    assert res["hesitation_score"] > 0.0
    assert res["recommended_backchannel"] == "HESITATION_SMOOTHER"

    # 2. Financial stress / resistance trigger
    res2 = tracker.update_epistemic_state("ippudu kudaradu paise nahi hain discount tagginchu")
    assert res2["epistemic_stance"] == "RESISTANT_FINANCIAL_STRESS"
    assert res2["recommended_backchannel"] == "EMPATHY_ESCALATE_DISCOUNT"

    # 3. Grounded cooperation trigger
    res3 = tracker.update_epistemic_state("ha sare gpay chesthanu send link")
    assert res3["epistemic_stance"] == "COOPERATIVE_GROUNDED"
    assert res3["recommended_backchannel"] == "STANDARD_ACK"


def test_voxcpm_speech_streaming_chunks():
    """Verify the frame generator yields 20ms sine-carrier frames @ 24kHz and says so."""
    engine = VoxCPMStreamingEngine()
    chunks = list(engine.stream_speech_chunks(
        text_prompt="Namaskaram andi, payment link WhatsApp lo share chesamu.",
        lang_code="te-IN",
        epistemic_mode="AUTO"
    ))

    assert len(chunks) > 0
    first_chunk = chunks[0]
    assert first_chunk["is_first_chunk"] is True
    assert first_chunk["first_frame_generation_ms"] < 45.0  # in-process budget
    assert first_chunk["synthesis"] == "sine_carrier_tone"
    assert first_chunk["audio_pcm16_included"] is False
    assert first_chunk["sample_rate_hz"] == 24000
    assert first_chunk["frame_duration_ms"] == 20
    assert first_chunk["audio_pcm16_bytes_len"] == 480 * 2  # 16-bit PCM (2 bytes/sample)

    last_chunk = chunks[-1]
    assert last_chunk["is_final_chunk"] is True


def test_voxcpm_barge_in_cut_off():
    """Verify the interruption reports a measured in-process transition, not a playback latency."""
    engine = VoxCPMStreamingEngine()
    cutoff = engine.handle_barge_in_interruption()
    assert cutoff["status"] == "STREAM_CUTOFF_IMMEDIATE"
    assert isinstance(cutoff["measured_transition_ms"], float)
    assert 0.0 <= cutoff["measured_transition_ms"] < 18.0
    assert cutoff["audio_pipeline_attached"] is False
    assert cutoff["audio_buffer"] == "none"
    assert "no acoustic cut-off is measured" in cutoff["measures"]
    assert "barge_in_latency_ms" not in cutoff


def test_voxcpm_api_stream_endpoint():
    """Verify POST /api/v1/b2b/voice/voxcpm-stream returns chunks with valid envelope."""
    payload = {
        "text_prompt": "Namaste, aapka invoice payment switch timeout hua tha.",
        "lang_code": "hi-IN",
        "epistemic_mode": "AUTO"
    }
    response = client.post("/api/v1/b2b/voice/voxcpm-stream", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["total_chunks_streamed"] > 0
    assert data["data"]["first_frame_generation_ms"] is not None
    assert data["data"]["audio_pcm16_included"] is False
    assert data["data"]["synthesis"] == "sine_carrier_tone"
    assert "time_to_first_audio_ms" not in data["data"]


def test_voxcpm_api_barge_in_endpoint():
    """Verify POST /api/v1/b2b/voice/voxcpm-barge-in returns immediate cutoff status."""
    response = client.post("/api/v1/b2b/voice/voxcpm-barge-in")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["status"] == "STREAM_CUTOFF_IMMEDIATE"
    assert data["data"]["audio_pipeline_attached"] is False
    assert "barge_in_latency_ms" not in data["data"]


def test_voxcpm_api_epistemics_endpoint():
    """Verify POST /api/v1/b2b/voice/voxcpm-epistemics updates epistemic stance."""
    payload = {
        "user_utterance": "dekhenge kal baat karte hain abhi busy",
        "acoustic_pause_ms": 1200.0
    }
    response = client.post("/api/v1/b2b/voice/voxcpm-epistemics", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["epistemic_stance"] in ["UNCERTAIN_HESITANT", "RESISTANT_FINANCIAL_STRESS"]


def test_voxcpm_openapi_makes_no_sub_20ms_or_audio_delivery_claim():
    """The published summaries must not promise a latency or audio this service does not produce."""
    schema = client.get("/openapi.json").json()
    stream = schema["paths"]["/api/v1/b2b/voice/voxcpm-stream"]["post"]["summary"].lower()
    barge = schema["paths"]["/api/v1/b2b/voice/voxcpm-barge-in"]["post"]["summary"].lower()
    for summary in (stream, barge):
        assert "18ms" not in summary
        assert "45ms" not in summary
    assert "no audio returned" in stream
    assert "in-process" in barge
