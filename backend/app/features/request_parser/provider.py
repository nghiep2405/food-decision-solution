"""LLM and Fake providers for FINAL-01 Conversational Request Parser."""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

import httpx

from app.data.contracts import SearchMode
from app.features.request_parser.algorithm import parse_vietnamese_request_deterministically
from app.features.request_parser.prompts import (
    DEFAULT_PARSER_MODEL_VERSION,
    PARSE_PROMPT_VERSION,
    PARSE_PROMPT_VERSION_V2,
    PARSER_MAX_TOKENS_V2,
    SYSTEM_PROMPT,
    SYSTEM_PROMPT_V2,
    build_parser_user_prompt,
    build_parser_user_prompt_v2,
)


class RequestParserAgentError(RuntimeError):
    """Raised when the live Request Parser LLM fails, times out, or is unconfigured."""


class RequestParserAgentProtocol(Protocol):
    @property
    def model_version(self) -> str:
        ...

    @property
    def prompt_version(self) -> str:
        ...

    def parse(
        self,
        text: str,
        *,
        entry_mode_hint: SearchMode | None = None,
    ) -> dict[str, Any]:
        ...


class FacultyRequestParserAgent:
    """Live Request Parser calling Faculty/OpenAI-compatible JSON Chat Completions API."""

    def __init__(
        self,
        *,
        api_base_url: str | None = None,
        api_key: str | None = None,
        model_name: str | None = None,
        prompt_version: str | None = None,
        timeout_seconds: float = 8.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        prompt_version = prompt_version or os.getenv("AI_PARSER_PROMPT_VERSION") or PARSE_PROMPT_VERSION_V2
        if prompt_version not in (PARSE_PROMPT_VERSION, PARSE_PROMPT_VERSION_V2):
            raise ValueError(f"Unknown parser prompt version: {prompt_version}")
        self._api_base_url = (
            api_base_url
            or os.getenv("AI_API_BASE_URL")
            or os.getenv("FACULTY_API_BASE_URL")
            or ""
        ).rstrip("/")
        self._api_key = (
            api_key
            or os.getenv("AI_API_KEY")
            or os.getenv("FACULTY_API_KEY")
            or ""
        )
        self._model_version = (
            model_name
            or os.getenv("AI_TEXT_MODEL")
            or os.getenv("FACULTY_TEXT_MODEL")
            or DEFAULT_PARSER_MODEL_VERSION
        )
        self._prompt_version = prompt_version
        self._timeout_seconds = timeout_seconds
        self._http_client = http_client

    @property
    def model_version(self) -> str:
        return self._model_version

    @property
    def prompt_version(self) -> str:
        return self._prompt_version

    def is_configured(self) -> bool:
        return bool(self._api_base_url and self._api_key)

    def parse(
        self,
        text: str,
        *,
        entry_mode_hint: SearchMode | None = None,
    ) -> dict[str, Any]:
        if not self.is_configured():
            raise RequestParserAgentError(
                "AI API credentials (AI_API_BASE_URL / AI_API_KEY) are not configured."
            )

        endpoint = (
            self._api_base_url
            if self._api_base_url.endswith("/chat/completions")
            else f"{self._api_base_url}/chat/completions"
        )
        if self._prompt_version == PARSE_PROMPT_VERSION_V2:
            request_body: dict[str, Any] = {
                "model": self._model_version,
                "temperature": 0.0,
                "max_tokens": PARSER_MAX_TOKENS_V2,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT_V2},
                    {"role": "user", "content": build_parser_user_prompt_v2(text, entry_mode_hint=entry_mode_hint)},
                ],
            }
        else:
            request_body = {
                "model": self._model_version,
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": build_parser_user_prompt(
                            text,
                            entry_mode_hint=entry_mode_hint,
                        ),
                    },
                ],
            }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        try:
            if self._http_client is not None:
                response = self._http_client.post(endpoint, json=request_body, headers=headers)
            else:
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    response = client.post(endpoint, json=request_body, headers=headers)
            response.raise_for_status()
            raw_payload = response.json()
            content_str = raw_payload["choices"][0]["message"]["content"]
            parsed = json.loads(content_str)
            if not isinstance(parsed, dict):
                raise ValueError("Expected JSON object from parser LLM.")
            return parsed
        except Exception as exc:
            raise RequestParserAgentError(f"Request Parser AI API failed: {exc}") from exc


class FakeRequestParserAgent:
    """Deterministic fake parser agent for CI/tests, supporting injected payloads or failure simulation."""

    def __init__(
        self,
        *,
        model_version: str = "fake-request-parser-v1",
        prompt_version: str = PARSE_PROMPT_VERSION,
        injected_payload: dict[str, Any] | None = None,
        should_fail: bool = False,
        error_message: str = "Simulated request parser failure",
    ) -> None:
        self._model_version = model_version
        self._prompt_version = prompt_version
        self._injected_payload = injected_payload
        self._should_fail = should_fail
        self._error_message = error_message
        self.call_count: int = 0

    @property
    def model_version(self) -> str:
        return self._model_version

    @property
    def prompt_version(self) -> str:
        return self._prompt_version

    def parse(
        self,
        text: str,
        *,
        entry_mode_hint: SearchMode | None = None,
    ) -> dict[str, Any]:
        self.call_count += 1
        if self._should_fail:
            raise RequestParserAgentError(self._error_message)
        if self._injected_payload is not None:
            return dict(self._injected_payload)

        outcome = parse_vietnamese_request_deterministically(
            text,
            entry_mode_hint=entry_mode_hint,
        )
        dumped = outcome.draft.model_dump(mode="json", by_alias=True)
        dumped["clarificationQuestions"] = outcome.clarification_questions
        dumped["confidence"] = outcome.confidence
        return dumped
