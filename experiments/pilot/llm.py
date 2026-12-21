"""Ollama decision client (docs/17 §3.1, §6 parse-failure rule).

A malformed output is re-asked once (with a derived seed: the same seed would reproduce the
same output deterministically); a second failure is recorded as `invalid`.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass

import httpx

from experiments.pilot import config

RETRY_SEED_OFFSET = 1_000_000


class ModelMismatch(RuntimeError):
    pass


@dataclass
class Decision:
    action: str              # "A" | "B" | "wait" | "invalid"
    reason: str
    raw: str
    attempts: int
    latency_s: float
    eval_tokens: int | None

    def as_dict(self) -> dict:
        return asdict(self)


def parse(raw: str) -> tuple[str, str] | None:
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(obj, dict) or obj.get("action") not in config.ACTIONS:
        return None
    reason = obj.get("reason")
    return obj["action"], reason if isinstance(reason, str) else ""


async def verify_model(client: httpx.AsyncClient, model: str | None = None) -> dict:
    """Verify model installation; enforce digest for pre-registered reference model."""
    target_model = model or config.MODEL
    tags = (await client.get(f"{config.OLLAMA_URL}/api/tags", timeout=10)).json()
    for m in tags.get("models", []):
        if m.get("name") == target_model:
            expected_digest = (config.MODEL_DIGEST if target_model == config.MODEL
                               else config.MODEL_REGISTRY.get(target_model, {}).get("digest"))
            if expected_digest and m.get("digest") != expected_digest:
                raise ModelMismatch(f"{target_model} digest {m.get('digest')} != pre-registered {expected_digest}")
            return {"name": m["name"], "digest": m["digest"], "details": m.get("details", {})}
    raise ModelMismatch(f"{target_model} is not installed in Ollama")


async def decide(client: httpx.AsyncClient, messages: list[dict], seed: int,
                 model: str | None = None) -> Decision:
    target_model = model or config.MODEL
    t0 = time.perf_counter()
    raw, tokens = "", None
    for attempt in (1, 2):
        body = {"model": target_model, "messages": messages, "stream": False,
                "think": config.THINK, "format": config.DECISION_SCHEMA,
                "options": {**config.OPTIONS,
                            "seed": seed if attempt == 1 else seed + RETRY_SEED_OFFSET}}
        try:
            r = await client.post(f"{config.OLLAMA_URL}/api/chat", json=body, timeout=600)
            j = r.json()
            raw = (j.get("message") or {}).get("content", "")
            tokens = j.get("eval_count")
        except (httpx.HTTPError, json.JSONDecodeError) as e:
            raw = f"<transport error: {type(e).__name__}>"
        parsed = parse(raw)
        if parsed is not None:
            return Decision(parsed[0], parsed[1], raw, attempt, time.perf_counter() - t0, tokens)
    return Decision("invalid", "", raw, 2, time.perf_counter() - t0, tokens)

