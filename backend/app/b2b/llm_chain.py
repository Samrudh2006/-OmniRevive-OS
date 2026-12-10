"""Open-weight model fallback chain.

Every model-backed path calls through this module so one provider being down or
out of free quota does not take the feature with it. Providers are tried in a
fixed order; the first one that returns usable text answers and is reported as
the answerer. The local engine is the last resort, and it is labelled as such
rather than being presented as a model response.

API keys are read from the environment only. Nothing here writes a key to disk
or returns one over HTTP.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

try:  # httpx is a runtime dependency; tests may stub it out.
    import httpx  # type: ignore
except Exception:  # pragma: no cover - httpx missing is reported per attempt
    httpx = None  # type: ignore


@dataclass(frozen=True)
class Provider:
    name: str
    key_env: str
    base_url: str
    model_env: Optional[str] = None
    default_model: Optional[str] = None
    label: str = ""
    kind: str = "openai"

    def api_key(self) -> Optional[str]:
        value = os.environ.get(self.key_env, "").strip()
        return value or None

    def model(self) -> Optional[str]:
        if self.model_env:
            override = os.environ.get(self.model_env, "").strip()
            if override:
                return override
        return self.default_model


# Order matters: Groq's open-weight gpt-oss first, then the free OpenRouter
# open-weight models, then the remaining free tiers, then the local engine.
PROVIDERS: List[Provider] = [
    Provider("groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1/chat/completions",
             "GROQ_MODEL", "openai/gpt-oss-120b", "Groq"),
    Provider("openrouter_gemma", "OPENROUTER_API_KEY", "https://openrouter.ai/api/v1/chat/completions",
             "OPENROUTER_GEMMA_MODEL", "google/gemma-4-31b-it:free", "OpenRouter"),
    Provider("openrouter_qwen", "OPENROUTER_API_KEY", "https://openrouter.ai/api/v1/chat/completions",
             "OPENROUTER_QWEN_MODEL", None, "OpenRouter"),
    Provider("mistral", "MISTRAL_API_KEY", "https://api.mistral.ai/v1/chat/completions",
             "MISTRAL_MODEL", "mistral-small-latest", "Mistral"),
    Provider("openrouter_nvidia", "OPENROUTER_API_KEY", "https://openrouter.ai/api/v1/chat/completions",
             "OPENROUTER_NVIDIA_MODEL", "nvidia/nemotron-3.5-lightning:free", "OpenRouter"),
    Provider("cerebras", "CEREBRAS_API_KEY", "https://api.cerebras.ai/v1/chat/completions",
             "CEREBRAS_MODEL", "gpt-oss-120b", "Cerebras"),
    # Gemini is not open-weight; it sits after the open-weight free tiers and
    # before the local engine, and only when its key is present.
    Provider("gemini", "GEMINI_API_KEY",
             "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
             "GEMINI_MODEL", "gemini-flash-latest", "Google Gemini", "gemini"),
]

LOCAL_ENGINE = "local"


@dataclass
class Attempt:
    provider: str
    model: Optional[str]
    status: str
    latency_ms: float
    detail: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "status": self.status,
            "latency_ms": round(self.latency_ms, 1),
            "detail": self.detail,
        }


@dataclass
class ChainAnswer:
    text: Optional[str]
    provider: str
    model: Optional[str]
    latency_ms: float
    attempts: List[Attempt] = field(default_factory=list)

    @property
    def answered_by_model(self) -> bool:
        return self.text is not None and self.provider != LOCAL_ENGINE

    def to_dict(self) -> Dict[str, Any]:
        return {
            "answered_by": self.provider,
            "model": self.model,
            "answered_by_model": self.answered_by_model,
            "latency_ms": round(self.latency_ms, 1),
            "attempts": [a.to_dict() for a in self.attempts],
        }


# Last answer produced in this process, so status endpoints can show which
# provider actually answered instead of only which keys exist.
LAST_ANSWER: Optional[ChainAnswer] = None


def chain_status() -> Dict[str, Any]:
    entries = []
    for provider in PROVIDERS:
        model = provider.model()
        key_present = provider.api_key() is not None
        if not model:
            state = "not_configured"
        elif not key_present:
            state = "no_key"
        else:
            state = "ready"
        entries.append({
            "provider": provider.name,
            "label": provider.label,
            "model": model,
            "key_env": provider.key_env,
            "key_present": key_present,
            "state": state,
        })
    entries.append({
        "provider": LOCAL_ENGINE,
        "label": "Local engine",
        "model": "espeak-ng + deterministic responder",
        "key_env": None,
        "key_present": True,
        "state": "fallback",
    })
    return {
        "chain": entries,
        "ready_providers": [e["provider"] for e in entries if e["state"] == "ready"],
        "last_answer": LAST_ANSWER.to_dict() if LAST_ANSWER else None,
    }


def _post_chat(provider: Provider, key: str, model: str, system: str, prompt: str,
               max_tokens: int, temperature: float, timeout: float) -> Attempt:
    if httpx is None:  # pragma: no cover
        return Attempt(provider.name, model, "no_http_client", 0.0, "httpx is not installed")
    headers = {"Content-Type": "application/json"}
    if provider.kind == "gemini":
        url = provider.base_url.format(model=model)
        params = {"key": key}
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature},
        }
    else:
        url = provider.base_url
        params = None
        headers["Authorization"] = f"Bearer {key}"
        if provider.name.startswith("openrouter"):
            headers["HTTP-Referer"] = "https://razorrevive-os.onrender.com"
            headers["X-Title"] = "OmniRevive OS"
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers=headers, json=body, params=params)
        elapsed = (time.perf_counter() - started) * 1000.0
        if resp.status_code != 200:
            detail = ""
            try:
                payload = resp.json()
                detail = str(payload.get("error", payload))[:160]
            except Exception:
                detail = (resp.text or "")[:160]
            return Attempt(provider.name, model, f"http_{resp.status_code}", elapsed, detail)
        data = resp.json()
        text = ""
        if provider.kind == "gemini":
            candidates = data.get("candidates") or []
            if candidates:
                parts = (candidates[0].get("content") or {}).get("parts") or []
                if parts:
                    text = parts[0].get("text") or ""
        else:
            choices = data.get("choices") or []
            if choices:
                text = (choices[0].get("message") or {}).get("content") or ""
        text = text.strip()
        if not text:
            return Attempt(provider.name, model, "empty", elapsed, "no content in response")
        return Attempt(provider.name, model, "answered", elapsed, text)
    except Exception as exc:  # timeout, connection error, bad JSON
        elapsed = (time.perf_counter() - started) * 1000.0
        return Attempt(provider.name, model, "error", elapsed, f"{type(exc).__name__}: {exc}"[:160])


def answer(system: str, prompt: str, max_tokens: int = 90, temperature: float = 0.7,
           timeout: float = 2.5, providers: Optional[List[Provider]] = None) -> ChainAnswer:
    """Try each provider in order and return the first real answer.

    When nothing answers, ``text`` is None and ``provider`` is ``local`` so the
    caller can use its own local response without pretending a model wrote it.
    """
    global LAST_ANSWER
    attempts: List[Attempt] = []
    started = time.perf_counter()
    for provider in providers if providers is not None else PROVIDERS:
        model = provider.model()
        key = provider.api_key()
        if not model:
            attempts.append(Attempt(provider.name, None, "not_configured", 0.0,
                                    f"set {provider.model_env} to enable this slot"))
            continue
        if not key:
            attempts.append(Attempt(provider.name, model, "no_key", 0.0,
                                    f"{provider.key_env} is not set"))
            continue
        attempt = _post_chat(provider, key, model, system, prompt, max_tokens, temperature, timeout)
        if attempt.status == "answered":
            result = ChainAnswer(attempt.detail, provider.name, model,
                                 (time.perf_counter() - started) * 1000.0, attempts + [attempt])
            LAST_ANSWER = result
            return result
        attempts.append(attempt)
    result = ChainAnswer(None, LOCAL_ENGINE, None, (time.perf_counter() - started) * 1000.0, attempts)
    LAST_ANSWER = result
    return result
