# 🎙️ Voice Epistemics & VoxCPM Frame Pipeline
> `Rule-based conversational epistemics, 24kHz sine-carrier frame metadata, and an interruption state transition. No neural speech model runs in this repository and no audio is returned by these routes.`

---

## 01 Purpose & Theoretical Foundations

This module is a **frame pipeline and a rule table**, not a speech model. It builds the frame contract a real TTS engine would fill and exercises the timing around it, so the shape and the plumbing can be tested before any model is wired in. The name VoxCPM comes from the OpenBMB research this contract was modelled on; nothing from that project is vendored or called here.

### What runs today:
1. **Epistemic stance heuristics**: keyword and pause rules over the caller's utterance produce a stance label (`NEUTRAL_INQUIRING`, `UNCERTAIN_HESITANT`, `RESISTANT_FINANCIAL_STRESS`, `COOPERATIVE_GROUNDED`) and select a canned backchannel phrase. No trained classifier, no acoustic model.
2. **Canned backchannels**: the phrase tables below are strings the pipeline can prepend to a prompt. The `[breath]` / `[pause:120ms]` markers are tags for a downstream engine; nothing in this repository interprets them into audio.
3. **Frame metadata**: 20ms frames at 24kHz of a deterministic 180-195 Hz sine carrier, 480 samples per frame. The routes return frame counts, sample rate, byte lengths and timing; **no PCM is returned to a caller**, so no time-to-first-audio for a listener is measured or claimed. `first_frame_generation_ms` is the measured in-process time to build the first frame.
4. **Interruption transition**: `voxcpm-barge-in` records the state change and reports its measured in-process duration. No audio pipeline is attached, so there is no buffer to purge and no acoustic cut-off latency; the payload states that explicitly.

---

## 02 Architectural Topology

```
                               ┌──────────────────────────────────────────────┐
                               │        CALLER UTTERANCE TEXT                 │
                               │        (no telephony audio attached)         │
                               └──────────────────────┬───────────────────────┘
                                                      │
                                           [VAD & Acoustic Framing]
                                                      │
                                                      ▼
                               ┌──────────────────────────────────────────────┐
                               │         EPISTEMIC STATE TRACKER              │
                               │   • Hesitation Score: [0.0 - 1.0]            │
                               │   • Grounding Level: [0.0 - 1.0]             │
                               │   • Stance: UNCERTAIN / RESISTANT / COOP     │
                               └──────────────────────┬───────────────────────┘
                                                      │
                                                      ▼
                               ┌──────────────────────────────────────────────┐
                               │      SINE-CARRIER FRAME GENERATOR            │
                               │   (20ms frames @ 24kHz, metadata only)       │
                               └──────────────────────┬───────────────────────┘
                                                      │
                          ┌───────────────────────────┴───────────────────────────┐
                          │                                                       │
                          ▼                                                       ▼
             ┌─────────────────────────┐                             ┌─────────────────────────┐
             │  FRAME METADATA EMITTER │                             │  INTERRUPTION TRANSITION│
             │  (JSON, no PCM payload) │                             │  (measured in-process)  │
             └─────────────────────────┘                             └─────────────────────────┘
```

---

## 03 Trilingual Indic Epistemic Backchannels

| Language | Hesitation Smoother | Empathy Escalation Cue | Confirmation Backchannel |
| :--- | :--- | :--- | :--- |
| **Telugu (`te-IN`)** | `"చూడండి..."`, `"ఒక్క నిమిషం అండి..."` | `"[breath:soft] హా... అర్థమైంది సర్ [pause:120ms]"` | `"ఖచ్చితంగా సర్, రికార్డ్ చేస్తున్నాను."` |
| **Hindi (`hi-IN`)** | `"देखिए..."`, `"एक मिनट रुकिए..."` | `"[breath:soft] हम्म... बिल्कुल समझ सकता हूँ [pause:120ms]"` | `"जी ठीक है, प्रॉमिस-टू-पे नोट कर लिया है।"` |
| **Indian English (`en-IN`)** | `"Look..."`, `"Just a moment..."` | `"[breath:soft] I completely understand [pause:120ms]"` | `"Perfect, locking in your Promise-to-Pay schedule."` |

---

## 04 What The Pipeline Measures

| Metric | Where it comes from | What it does not tell you |
| :--- | :--- | :--- |
| **`first_frame_generation_ms`** | `time.perf_counter()` around building the first 20ms frame, returned by `voxcpm-stream` | Time until a listener hears anything: no audio is delivered by this route |
| **`measured_transition_ms`** | `time.perf_counter()` around the interruption state change, returned by `voxcpm-barge-in` | Acoustic cut-off latency: no audio pipeline is attached to this service |
| **Sample rate / frame duration** | Engine constants: 24,000 Hz, 20ms, 480 samples per frame | Whether a frame contains speech: the frames are a sine carrier |
| **Frame byte length** | `len(pcm_bytes)` for one generated frame (960 bytes at 16-bit) | That the bytes were sent anywhere; `audio_pcm16_included` is `false` |

Earlier revisions of this document listed "TTFA 38.4ms" and "barge-in 14.8ms" as verified values. The 14.8ms figure was a literal in the code and the TTFA figure described frame construction, not audio delivery. Both are gone; the measured values above are what the endpoints return on a run.

---

## 05 REST Endpoints

- `POST /api/v1/b2b/voice/voxcpm-stream`: Returns frame metadata for the sine-carrier generator (frame count, sample rate, per-frame byte length, `first_frame_generation_ms`). No audio is returned.
- `POST /api/v1/b2b/voice/voxcpm-barge-in`: Records an interruption state transition and returns its measured in-process duration. No audio pipeline is attached.
- `POST /api/v1/b2b/voice/voxcpm-epistemics`: Updates the epistemic stance from the caller's utterance text and returns the stance, hesitation score and selected backchannel phrase.
