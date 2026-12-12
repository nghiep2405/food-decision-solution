"""Shared helpers for live Faculty AI evaluations (FINAL-01 / FINAL-05).

Design rules (see task_assign_7_12 §2):
- Secrets are read from the process environment or an explicit ``--env-file`` and are
  NEVER written to disk. Every string persisted by the live harnesses goes through
  :class:`Redactor` first, and request headers are never recorded.
- Each live call is made exactly once; the recorded response is then replayed through the
  production guardrail/fallback code so several views (raw, guardrailed, production timeout
  policy) are computed from the same API response.
- Live artifacts are written to their own ``live-faculty-ai/`` folder and never overwrite
  offline baseline files.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

import httpx


SECRET_ENV_NAMES: tuple[str, ...] = (
    "AI_API_KEY",
    "FACULTY_API_KEY",
    "FACULTY_AI_API_KEY",
    "LLM_API_KEY",
)


def load_env_file(path: str | os.PathLike[str]) -> dict[str, str]:
    """Parse a dotenv file (CRLF tolerant) without executing it."""

    values: dict[str, str] = {}
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip().lstrip("﻿")
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export ") :].strip()
        values[key] = value.strip().strip('"').strip("'")
    return values


@dataclass(frozen=True, slots=True)
class LiveAIConfig:
    base_url: str
    api_key: str = field(repr=False)
    model: str

    @classmethod
    def resolve(
        cls,
        *,
        env_file: str | None = None,
        model_override: str | None = None,
    ) -> "LiveAIConfig":
        file_values = load_env_file(env_file) if env_file else {}

        def pick(*names: str) -> str:
            for name in names:
                value = os.getenv(name) or file_values.get(name)
                if value:
                    return value
            return ""

        base_url = pick("AI_API_BASE_URL", "FACULTY_API_BASE_URL", "FACULTY_AI_API_URL")
        api_key = pick("AI_API_KEY", "FACULTY_API_KEY", "FACULTY_AI_API_KEY")
        model = model_override or pick("AI_TEXT_MODEL", "FACULTY_TEXT_MODEL", "FACULTY_AI_MODEL")
        missing = [
            name
            for name, value in (("base URL", base_url), ("API key", api_key), ("model", model))
            if not value
        ]
        if missing:
            raise SystemExit(
                "Live Faculty AI config missing: "
                + ", ".join(missing)
                + ". Set AI_API_BASE_URL / AI_API_KEY / AI_TEXT_MODEL or pass --env-file."
            )
        return cls(base_url=base_url.rstrip("/"), api_key=api_key, model=model)

    def public_dict(self) -> dict[str, str]:
        host = re.sub(r"^https?://", "", self.base_url).split("/")[0]
        return {"apiHost": host, "model": self.model}


class Redactor:
    """Remove API keys / bearer tokens from any string or JSON-like structure."""

    _GENERIC_PATTERNS = (
        re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{8,}"),
        re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"),
    )

    def __init__(self, secrets: Iterable[str]) -> None:
        self._secrets = sorted({s for s in secrets if s and len(s) >= 6}, key=len, reverse=True)

    @classmethod
    def from_config(cls, config: LiveAIConfig | None, *, env_file: str | None = None) -> "Redactor":
        secrets: list[str] = []
        if config is not None:
            secrets.append(config.api_key)
        file_values = load_env_file(env_file) if env_file else {}
        for name in SECRET_ENV_NAMES:
            for source in (os.environ, file_values):
                if source.get(name):
                    secrets.append(source[name])
        return cls(secrets)

    def text(self, value: str) -> str:
        for secret in self._secrets:
            value = value.replace(secret, "<REDACTED>")
        for pattern in self._GENERIC_PATTERNS:
            value = pattern.sub("<REDACTED>", value)
        return value

    def obj(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.obj(v) for v in value]
        if isinstance(value, dict):
            return {self.text(str(k)): self.obj(v) for k, v in value.items()}
        return value

    def assert_clean(self, path: Path) -> None:
        content = path.read_text(encoding="utf-8")
        for secret in self._secrets:
            if secret in content:
                raise RuntimeError(f"Secret leaked into {path.name}; refusing to keep it.")


@dataclass(slots=True)
class RecordedCall:
    started_at: str
    latency_ms: float
    status_code: int | None
    response_text: str | None
    error_type: str | None
    error_message: str | None
    cache_hit: bool | None = None
    upstream_model: str | None = None
    server_duration_ms: float | None = None


class RecordingTransport(httpx.BaseTransport):
    """httpx transport that records wall-clock latency, status and body of each call."""

    # LiteLLM gateway in front of the faculty vLLM caches identical prompts. A cache hit would make
    # latency and run-to-run stability meaningless, so every evaluation call asks to bypass it.
    NO_CACHE_BODY: dict[str, Any] = {"cache": {"no-cache": True}}

    def __init__(self, inner: httpx.BaseTransport | None = None, *, bypass_cache: bool = True) -> None:
        self._inner = inner or httpx.HTTPTransport()
        self._bypass_cache = bypass_cache
        self.calls: list[RecordedCall] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self._bypass_cache and request.method == "POST" and request.content:
            body = json.loads(request.content.decode("utf-8"))
            body.update(self.NO_CACHE_BODY)
            headers = {k: v for k, v in request.headers.items() if k.lower() != "content-length"}
            request = httpx.Request(request.method, request.url, headers=headers, json=body, extensions=request.extensions)
        started = datetime.now(timezone.utc).isoformat()
        t0 = time.perf_counter()
        try:
            response = self._inner.handle_request(request)
            response.read()
        except httpx.TimeoutException as exc:
            self.calls.append(
                RecordedCall(started, (time.perf_counter() - t0) * 1000.0, None, None, "timeout", str(exc))
            )
            raise
        except Exception as exc:  # noqa: BLE001 - recorded then re-raised
            self.calls.append(
                RecordedCall(
                    started, (time.perf_counter() - t0) * 1000.0, None, None, "request_error", f"{type(exc).__name__}: {exc}"
                )
            )
            raise
        latency = (time.perf_counter() - t0) * 1000.0
        dur = response.headers.get("x-litellm-response-duration-ms")
        self.calls.append(
            RecordedCall(
                started,
                latency,
                response.status_code,
                response.text,
                None if response.status_code < 400 else "http_error",
                None if response.status_code < 400 else f"HTTP {response.status_code}",
                cache_hit="x-litellm-cache-key" in response.headers,
                upstream_model=response.headers.get("x-litellm-model-name"),
                server_duration_ms=round(float(dur), 1) if dur else None,
            )
        )
        return response


def classify_completion(call: RecordedCall | None) -> dict[str, Any]:
    """Classify a recorded chat-completion call into error type / content / usage."""

    out: dict[str, Any] = {
        "errorType": None,
        "errorMessage": None,
        "httpStatus": None,
        "content": None,
        "parsedJson": None,
        "usage": None,
        "finishReason": None,
        "servedModel": None,
        "aiLatencyMs": None,
        "cacheHit": None,
        "upstreamModel": None,
        "serverDurationMs": None,
    }
    if call is None:
        out["errorType"] = "no_call"
        return out
    out["httpStatus"] = call.status_code
    out["aiLatencyMs"] = round(call.latency_ms, 1)
    out["cacheHit"] = call.cache_hit
    out["upstreamModel"] = call.upstream_model
    out["serverDurationMs"] = call.server_duration_ms
    if call.error_type:
        out["errorType"] = call.error_type
        out["errorMessage"] = call.error_message
        if call.response_text:
            out["content"] = call.response_text[:2000]
        return out
    try:
        payload = json.loads(call.response_text or "")
        choice = payload["choices"][0]
        content = choice["message"]["content"]
        out["usage"] = payload.get("usage")
        out["finishReason"] = choice.get("finish_reason")
        out["servedModel"] = payload.get("model")
    except Exception as exc:  # noqa: BLE001
        out["errorType"] = "invalid_envelope"
        out["errorMessage"] = f"{type(exc).__name__}: {exc}"
        out["content"] = (call.response_text or "")[:2000]
        return out
    out["content"] = content
    try:
        parsed = json.loads(content)
    except Exception as exc:  # noqa: BLE001
        out["errorType"] = "invalid_json"
        out["errorMessage"] = f"{type(exc).__name__}: {exc}"
        return out
    if not isinstance(parsed, dict):
        out["errorType"] = "non_object_json"
        out["errorMessage"] = f"Expected JSON object, got {type(parsed).__name__}"
        return out
    out["parsedJson"] = parsed
    return out


def default_transport() -> httpx.BaseTransport:
    """Real HTTP transport that honours HTTPS_PROXY / SSL_CERT_FILE like ``httpx.Client`` does."""

    proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or None
    verify: Any = os.getenv("SSL_CERT_FILE") or os.getenv("REQUESTS_CA_BUNDLE") or True
    return httpx.HTTPTransport(proxy=proxy, verify=verify)


def make_fake_transport(responder: Callable[[dict[str, Any]], dict[str, Any]], *, delay_s: float = 0.0) -> httpx.MockTransport:
    """Offline mock of an OpenAI-compatible endpoint (only for dry runs of the harness)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if delay_s:
            time.sleep(delay_s)
        body = json.loads(request.content.decode("utf-8"))
        content = responder(body)
        return httpx.Response(
            200,
            json={
                "id": "fake",
                "model": body.get("model"),
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(content, ensure_ascii=False)}}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            },
        )

    return httpx.MockTransport(handler)


def p95(values: list[float]) -> float | None:
    """P95 with the same nearest-rank index rule as the offline FINAL-01 baseline."""

    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
    return round(ordered[idx], 1)


def mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def files_fingerprint(paths: Iterable[Path], root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        for p in paths
        if p.exists()
    }


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_jsonl(path: Path, record: dict[str, Any], redactor: Redactor) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(redactor.obj(record), ensure_ascii=False)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def write_json(path: Path, data: Any, redactor: Redactor) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(redactor.obj(data), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    redactor.assert_clean(path)


def write_text(path: Path, text: str, redactor: Redactor) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(redactor.text(text), encoding="utf-8")
    redactor.assert_clean(path)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
