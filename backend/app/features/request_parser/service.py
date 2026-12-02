"""Service layer for FINAL-01 Conversational Request Parser."""

from __future__ import annotations

import sqlite3
import time
import uuid
from datetime import datetime, timezone

from app.data.contracts import ParsedRequestDraft
from app.data.database import connect_database, initialize_database
from app.data.repositories import RequestParseRepository
from app.features.request_parser.algorithm import (
    parse_vietnamese_request_deterministically,
    sanitize_and_validate_agent_output,
)
from app.features.request_parser.prompts import (
    PARSE_PROMPT_VERSION,
    RULE_FALLBACK_MODEL_VERSION,
)
from app.features.request_parser.provider import (
    FacultyRequestParserAgent,
    RequestParserAgentError,
    RequestParserAgentProtocol,
)
from app.features.request_parser.schemas import ParseRequestInput


class RequestParserService:
    """Parse natural-language Vietnamese requests into a validated SearchContextDraft."""

    def __init__(
        self,
        *,
        connection: sqlite3.Connection | None = None,
        database_path: str | None = None,
        agent: RequestParserAgentProtocol | None = None,
        persist_runs: bool = True,
    ) -> None:
        self._external_connection = connection
        self._database_path = database_path
        self._agent = agent or FacultyRequestParserAgent()
        self._persist_runs = persist_runs

    def _acquire_connection(self) -> tuple[sqlite3.Connection, bool]:
        if self._external_connection is not None:
            return self._external_connection, False
        initialize_database(self._database_path)
        return connect_database(self._database_path), True

    def parse_request(self, payload: ParseRequestInput) -> ParsedRequestDraft:
        start_ns = time.perf_counter_ns()
        parse_run_id = f"parse-{uuid.uuid4().hex[:12]}"

        used_agent = False
        model_version = RULE_FALLBACK_MODEL_VERSION
        prompt_version = PARSE_PROMPT_VERSION
        warnings: list[str] = []

        try:
            raw_agent_output = self._agent.parse(
                payload.text,
                entry_mode_hint=payload.entry_mode_hint,
            )
            outcome = sanitize_and_validate_agent_output(
                raw_agent_output,
                payload.text,
                entry_mode_hint=payload.entry_mode_hint,
            )
            used_agent = True
            model_version = self._agent.model_version
            prompt_version = self._agent.prompt_version
            warnings.extend(outcome.warnings)
            parse_status = outcome.parse_status
        except RequestParserAgentError as exc:
            outcome = parse_vietnamese_request_deterministically(
                payload.text,
                entry_mode_hint=payload.entry_mode_hint,
            )
            used_agent = False
            model_version = RULE_FALLBACK_MODEL_VERSION
            prompt_version = PARSE_PROMPT_VERSION
            warnings.append(
                f"AI parser không khả dụng ({exc}); đã sử dụng bộ phân tích quy tắc tiếng Việt cục bộ."
            )
            warnings.extend(outcome.warnings)
            parse_status = (
                "needs_clarification"
                if outcome.parse_status == "needs_clarification"
                else "fallback"
            )

        elapsed_ms = max(1, int((time.perf_counter_ns() - start_ns) / 1_000_000))

        result = ParsedRequestDraft(
            parse_run_id=parse_run_id,
            original_text=payload.text,
            search_context_draft=outcome.draft,
            extracted_fields=outcome.extracted_fields,
            missing_fields=outcome.missing_fields,
            clarification_questions=outcome.clarification_questions,
            confidence=outcome.confidence,
            parse_status=parse_status,
            used_agent=used_agent,
            model_version=model_version,
            prompt_version=prompt_version,
            latency_ms=elapsed_ms,
            warnings=warnings,
        )

        if self._persist_runs:
            self._persist_parse_run(result)

        return result

    def _persist_parse_run(self, draft: ParsedRequestDraft) -> None:
        connection, should_close = self._acquire_connection()
        try:
            repo = RequestParseRepository(connection)
            repo.save(draft, created_at=datetime.now(timezone.utc).isoformat())
        finally:
            if should_close:
                connection.close()
