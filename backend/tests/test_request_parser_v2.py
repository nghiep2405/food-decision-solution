"""FINAL-01 v2: gating policy, prompt v2 request shape and rule-first merge guardrails (no network)."""

from __future__ import annotations

import json

import httpx

from app.data.contracts import SearchMode
from app.features.request_parser.algorithm import merge_agent_with_rule_v2
from app.features.request_parser.prompts import PARSE_PROMPT_VERSION_V2, PARSER_MAX_TOKENS_V2
from app.features.request_parser.provider import FacultyRequestParserAgent, FakeRequestParserAgent
from app.features.request_parser.schemas import ParseRequestInput
from app.features.request_parser.service import RequestParserService


def test_gated_policy_skips_ai_when_rule_is_confident():
    agent = FakeRequestParserAgent()
    svc = RequestParserService(agent=agent, persist_runs=False, ai_policy="gated")
    out = svc.parse_request(ParseRequestInput(text="Tìm quán bún bò Huế quanh Quận 1 dưới 85k"))
    assert agent.call_count == 0 and out.used_agent is False
    assert out.search_context_draft.mode == SearchMode.DIRECT


def test_gated_policy_calls_ai_for_low_confidence_and_survives_schema_error():
    agent = FakeRequestParserAgent(injected_payload={"mode": "direct", "budgetAmount": "rất nhiều"})
    svc = RequestParserService(agent=agent, persist_runs=False, ai_policy="gated")
    out = svc.parse_request(ParseRequestInput(text="Tối nay đi 4 người ở Quận 1 khoảng 120k mỗi người"))
    assert agent.call_count == 1
    assert out.used_agent is False  # schema error → rule fallback instead of HTTP 500
    assert out.search_context_draft.mode is None


def test_g1_forces_clarification_without_preference_evidence():
    res = merge_agent_with_rule_v2({"mode": "recommendation", "dinerCount": 4}, "Tối nay đi 4 người ở Quận 1 khoảng 120k mỗi người")
    assert res.draft.mode is None and res.clarification_questions
    assert res.draft.per_person_budget == 120000 and res.draft.area_preference == "Quận 1"


def test_g2_keeps_competing_dishes_ambiguous_and_query_prefers_specific_agent_name():
    res = merge_agent_with_rule_v2({"mode": "direct", "query": "phở"}, "Phở hay bún chả đây, trưa nay ở Quận 1")
    assert res.draft.mode is None
    res2 = merge_agent_with_rule_v2({"mode": "direct", "query": "hủ tiếu Nam Vang"}, "Tìm quán hủ tiếu Nam Vang ở Quận 5 dưới 70k")
    assert res2.draft.mode == SearchMode.DIRECT and res2.draft.query == "hủ tiếu Nam Vang"
    assert res2.draft.per_person_budget == 70000


def test_v2_request_uses_compact_prompt_and_max_tokens():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{\"mode\": null}"}}]})

    agent = FacultyRequestParserAgent(
        api_base_url="https://x.invalid/v1", api_key="k" * 10, model_name="m", http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    assert agent.prompt_version == PARSE_PROMPT_VERSION_V2
    agent.parse("Có quán nào gần đây không")
    assert seen["max_tokens"] == PARSER_MAX_TOKENS_V2 and seen["temperature"] == 0.0
    assert seen["messages"][1]["content"].startswith("Câu")
