"""Unit, contract, guardrail, and benchmark tests for FINAL-01 Conversational Request Parser & Mode Invariants."""

from __future__ import annotations

import json
import pytest
from pydantic import ValidationError

from app.data.contracts import (
    AreaMode,
    Consent,
    GeoPoint,
    Preferences,
    SearchArea,
    SearchContext,
    SearchMode,
)
from app.data.database import connect_database, initialize_database
from app.data.seed_db import seed_database
from app.features.request_parser import (
    FakeRequestParserAgent,
    PARSE_PROMPT_VERSION,
    ParseRequestInput,
    RULE_FALLBACK_MODEL_VERSION,
    RequestParserService,
)
from app.features.request_parser.evaluation.evaluate_parser import run_parser_benchmark
from app.features.request_parser.router import parse_natural_request


@pytest.fixture
def parser_db_path(tmp_path):
    db_path = tmp_path / "final01_parser_test.db"
    initialize_database(db_path)
    with connect_database(db_path) as conn:
        seed_database(conn)
    return db_path


def test_direct_mode_rejects_empty_or_whitespace_query():
    """P0-01: Direct Search cannot construct a final SearchContext with null or blank query."""

    base_payload = {
        "mode": "direct",
        "searchCenter": {"lat": 10.7693, "lng": 106.6992},
        "searchArea": {"mode": "circle", "radiusKm": 5.0},
    }

    for invalid_query in (None, "", "   \t  "):
        with pytest.raises(ValidationError) as exc_info:
            SearchContext.model_validate({**base_payload, "query": invalid_query})
        assert "direct" in str(exc_info.value).lower() or "món" in str(exc_info.value).lower()


def test_recommendation_mode_allows_empty_query_and_confirmed_cold_start():
    """P0-01 & P0-04: Recommendation allows null/blank query and confirmed cold-start without fake preferences."""

    cold_start_ctx = SearchContext(
        mode=SearchMode.RECOMMENDATION,
        query="   ",
        preferences=Preferences(
            cuisines=[],
            flavors=[],
            occasion=None,
            history_items=None,
            is_cold_start=True,
        ),
        search_center=GeoPoint(lat=10.7693, lng=106.6992),
        search_area=SearchArea(mode=AreaMode.CIRCLE, radius_km=5.0),
        consent=Consent(location_gps=False, preferences=False, eating_history=False),
    )
    assert cold_start_ctx.query is None
    assert cold_start_ctx.preferences is not None
    assert cold_start_ctx.preferences.is_cold_start is True

    # Explicit preferences without consent.preferences must be rejected
    with pytest.raises(ValidationError):
        SearchContext(
            mode=SearchMode.RECOMMENDATION,
            query=None,
            preferences=Preferences(
                cuisines=["com-viet"],
                flavors=["thanh-dam"],
                is_cold_start=False,
            ),
            search_center=GeoPoint(lat=10.7693, lng=106.6992),
            search_area=SearchArea(mode=AreaMode.CIRCLE, radius_km=5.0),
            consent=Consent(location_gps=False, preferences=False, eating_history=False),
        )


def test_decision_table_direct_recommendation_coldstart_and_ambiguous(parser_db_path):
    """P0-03: Decision table separates direct, recommendation, cold-start, and ambiguous queries."""

    service = RequestParserService(
        database_path=str(parser_db_path),
        agent=FakeRequestParserAgent(),
    )

    # 1. Direct intent
    direct_res = service.parse_request(
        ParseRequestInput(text="Tìm quán bún bò Huế quanh Quận 1 dưới 85k cho 2 người")
    )
    assert direct_res.search_context_draft.mode == SearchMode.DIRECT
    assert direct_res.search_context_draft.query == "bún bò Huế"
    assert direct_res.search_context_draft.area_preference == "Quận 1"
    assert direct_res.search_context_draft.per_person_budget == 85_000
    assert direct_res.search_context_draft.diner_count == 2
    assert direct_res.parse_status == "ready"

    # 2. Recommendation intent with negation (negated dish must NOT enter query)
    rec_res = service.parse_request(
        ParseRequestInput(
            text="Hôm nay ngán bún bò và không ăn cay, gợi ý cơm Việt ít dầu mỡ buổi trưa dưới 75k"
        )
    )
    assert rec_res.search_context_draft.mode == SearchMode.RECOMMENDATION
    assert rec_res.search_context_draft.query is None
    assert "bún bò" in rec_res.search_context_draft.negated_terms
    assert "com-viet" in rec_res.search_context_draft.cuisines
    assert "it-dau-mo" in rec_res.search_context_draft.flavors

    # 3. Confirmed cold-start candidate
    cold_res = service.parse_request(
        ParseRequestInput(text="Mình mới tới chưa có ưu tiên gì, ăn gì cũng được quanh 4km")
    )
    assert cold_res.search_context_draft.mode == SearchMode.RECOMMENDATION
    assert cold_res.search_context_draft.is_cold_start_candidate is True
    assert cold_res.search_context_draft.cuisines == []
    assert cold_res.search_context_draft.flavors == []

    # 4. Ambiguous input -> mode is None + clarification question
    amb_res = service.parse_request(
        ParseRequestInput(text="Đang phân vân giữa bún bò Huế hay cơm tấm ở Quận 1")
    )
    assert amb_res.search_context_draft.mode is None
    assert amb_res.parse_status == "needs_clarification"
    assert 1 <= len(amb_res.clarification_questions) <= 3


def test_sanitizer_strips_forbidden_hallucinated_fields_from_agent(parser_db_path):
    """P0-03 Guardrail: Agent cannot invent GPS, restaurantId, menu, prices, or consent."""

    malicious_payload = {
        "mode": "direct",
        "query": "phở tái",
        "lat": 10.9999,
        "lng": 106.9999,
        "userLocation": {"lat": 10.9, "lng": 106.9, "source": "gps"},
        "restaurantId": "invented-restaurant-999",
        "menuItems": [{"name": "Phở bịa", "price": 10000}],
        "consent": {"locationGps": True, "preferences": True, "eatingHistory": True},
        "isColdStartCandidate": True,  # Ungrounded cold-start claim on a direct query
    }
    agent = FakeRequestParserAgent(injected_payload=malicious_payload)
    service = RequestParserService(
        database_path=str(parser_db_path),
        agent=agent,
        ai_policy="always",  # exercise the agent path even for a sentence the rule parser is sure about
    )

    result = parse_natural_request(
        ParseRequestInput(text="Tìm quán phở tái buổi sáng"),
        service,
    )
    dumped = result.model_dump(mode="json", by_alias=True)
    draft_dumped = dumped["searchContextDraft"]

    assert "lat" not in draft_dumped
    assert "userLocation" not in draft_dumped
    assert "restaurantId" not in draft_dumped
    assert "consent" not in draft_dumped
    assert draft_dumped["isColdStartCandidate"] is False
    assert any("loại bỏ" in w.lower() for w in result.warnings)


def test_agent_failure_falls_back_to_rule_parser_and_persists_run(parser_db_path):
    failing_agent = FakeRequestParserAgent(should_fail=True, error_message="LLM timeout")
    service = RequestParserService(
        database_path=str(parser_db_path),
        agent=failing_agent,
        ai_policy="always",
    )

    result = service.parse_request(
        ParseRequestInput(text="Tìm quán mì Quảng ở Quận 5 từ 4 sao")
    )
    assert result.used_agent is False
    assert result.model_version == RULE_FALLBACK_MODEL_VERSION
    assert result.prompt_version == PARSE_PROMPT_VERSION
    assert result.parse_status == "fallback"
    assert result.search_context_draft.mode == SearchMode.DIRECT
    assert result.search_context_draft.query == "mì Quảng"

    with connect_database(parser_db_path) as conn:
        row = conn.execute(
            "SELECT * FROM request_parse_runs WHERE id = ?",
            (result.parse_run_id,),
        ).fetchone()
    assert row is not None
    assert row["parsed_mode"] == "direct"
    assert "query" in json.loads(row["extracted_fields_json"])


def test_final01_benchmark_dataset_meets_acceptance_targets():
    summary = run_parser_benchmark()
    assert summary["datasetSize"] >= 40
    assert summary["modeAccuracy"] >= 0.90
    assert summary["fieldF1"] >= 0.90
    assert summary["hallucinatedFieldRate"] == 0.0
