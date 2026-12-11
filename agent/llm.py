"""LLM client. Uses a local model through Ollama (free, runs offline, no data leaves the machine)."""
from __future__ import annotations

import json
import os

import requests

DEFAULT_HOST = os.environ.get("AGENT_OLLAMA_URL", "http://localhost:11434")

DECISIONS = {"FALSE_POSITIVE", "TRUE_MATCH", "NEEDS_REVIEW"}


class LLMError(Exception):
    pass


class OllamaClient:
    def __init__(self, model: str = "qwen2.5:3b", host: str = DEFAULT_HOST, timeout: int = 180):
        self.model = model
        self.host = host.rstrip("/")
        self.timeout = timeout

    def status(self) -> tuple[bool, str]:
        """Return (ready, message) for the UI."""
        try:
            r = requests.get(f"{self.host}/api/tags", timeout=3)
            r.raise_for_status()
        except requests.RequestException:
            return False, "Ollama is not running"
        names = {m.get("name", "") for m in r.json().get("models", [])}
        if self.model in names or f"{self.model}:latest" in names:
            return True, f"Ready: {self.model}"
        return False, f"Model '{self.model}' not pulled (run: ollama pull {self.model})"

    def chat_json(self, system: str, user: str) -> dict:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "format": "json",
            "stream": False,
            "options": {"temperature": 0},
        }
        try:
            r = requests.post(f"{self.host}/api/chat", json=payload, timeout=self.timeout)
            r.raise_for_status()
            content = r.json()["message"]["content"]
            return json.loads(content)
        except (requests.RequestException, KeyError, json.JSONDecodeError) as exc:
            raise LLMError(str(exc)) from exc


def validate_decision(raw: dict) -> dict:
    """Schema check on model output. Anything invalid is rejected, never guessed."""
    decision = str(raw.get("decision", "")).upper().strip()
    if decision not in DECISIONS:
        raise LLMError(f"Invalid decision '{decision}'")
    try:
        confidence = float(raw.get("confidence"))
    except (TypeError, ValueError) as exc:
        raise LLMError("Missing or non-numeric confidence") from exc
    if confidence > 1:  # some small models answer 0-100
        confidence /= 100
    if not 0 <= confidence <= 1:
        raise LLMError(f"Confidence out of range: {confidence}")
    rationale = str(raw.get("rationale", "")).strip()
    if len(rationale) < 20:
        raise LLMError("Rationale too short to be auditable")
    factors = raw.get("key_factors") or []
    if not isinstance(factors, list):
        factors = [str(factors)]
    return {
        "decision": decision,
        "confidence": round(confidence, 2),
        "rationale": rationale,
        "key_factors": [str(f) for f in factors][:5],
    }
