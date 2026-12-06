from __future__ import annotations

import json

import pytest

from app.core.errors import AppError
from app.data.contracts import (
    AreaMode,
    BudgetInput,
    BudgetMode,
    CandidateSource,
    Consent,
    GeoPoint,
    Preferences,
    SearchArea,
    SearchContext,
    SearchFilters,
    SearchMode,
)
from app.data.database import connect_database, initialize_database
from app.data.seed_db import seed_database
from app.features.feedback_refinement.schemas import (
    FeedbackCreateRequest,
    RefinementRequest,
)
from app.features.feedback_refinement.service import FeedbackRefinementService
from app.features.feedback_refinement.router import submit_feedback
from app.features.recommendation import FakeRecommendationAgent, RecommendationService
from app.features.recommendation.prompts import FALLBACK_MODEL_VERSION


@pytest.fixture
def services(tmp_path):
    database_path = tmp_path / "feedback_refinement.db"
    initialize_database(database_path)
    connection = connect_database(database_path)
    seed_database(connection)
    recommendation = RecommendationService(
        connection=connection,
        agent=FakeRecommendationAgent(),
    )
    feedback = FeedbackRefinementService(
        connection=connection,
        recommendation_service=recommendation,
    )
    try:
        yield connection, recommendation, feedback
    finally:
        connection.close()


def _context(mode: SearchMode = SearchMode.RECOMMENDATION) -> SearchContext:
    return SearchContext(
        mode=mode,
        query="bún bò" if mode == SearchMode.DIRECT else "",
        preferences=Preferences(
            cuisines=["vietnamese"],
            flavors=[],
            is_cold_start=False,
        ),
        search_center=GeoPoint(lat=10.7693, lng=106.6992),
        search_area=SearchArea(mode=AreaMode.CIRCLE, radius_km=6),
        budget=BudgetInput(
            mode=BudgetMode.PER_PERSON,
            amount=100_000,
            per_person_budget=100_000,
            total_budget=200_000,
        ),
        diner_count=2,
        filters=SearchFilters(min_rating=4, open_now=False),
        consent=Consent(preferences=True),
        candidate_source=CandidateSource.LOCAL,
    )


def test_too_far_excludes_target_and_creates_child_decision(services):
    connection, recommendation, feedback = services
    parent = recommendation.recommend_with_metadata(_context())
    target_id = parent.items[0].restaurant.id

    result = feedback.refine(
        RefinementRequest.model_validate(
            {
                "parentDecisionRunId": parent.decision_run_id,
                "feedback": {
                    "kind": "session_refinement",
                    "targetType": "restaurant",
                    "targetId": target_id,
                    "feedbackType": "too_far",
                },
            }
        )
    )

    assert result.parent_decision_run_id == parent.decision_run_id
    assert result.iteration == 2
    assert target_id in result.excluded_restaurant_ids
    assert target_id not in {item.restaurant.id for item in result.items}
    row = connection.execute(
        "SELECT * FROM decision_runs WHERE id = ?", (result.decision_run_id,)
    ).fetchone()
    assert row["parent_decision_run_id"] == parent.decision_run_id
    assert json.loads(row["applied_feedback_json"]) == ["too_far"]


@pytest.mark.parametrize("feedback_type", ["too_expensive", "exclude_restaurant"])
def test_restaurant_refinement_types_remove_only_the_selected_candidate(
    services, feedback_type
):
    _connection, recommendation, feedback = services
    parent = recommendation.recommend_with_metadata(_context())
    target_id = parent.items[0].restaurant.id
    result = feedback.refine(
        RefinementRequest.model_validate(
            {
                "parentDecisionRunId": parent.decision_run_id,
                "feedback": {
                    "kind": "session_refinement",
                    "targetType": "restaurant",
                    "targetId": target_id,
                    "feedbackType": feedback_type,
                },
            }
        )
    )
    assert target_id not in {item.restaurant.id for item in result.items}
    assert result.search_context["budget"]["amount"] == 100_000
    assert result.search_context["searchArea"]["radiusKm"] == 6


def test_change_dish_preserves_direct_mode_and_hard_filters(services):
    _connection, recommendation, feedback = services
    parent = recommendation.recommend_with_metadata(_context(SearchMode.DIRECT))

    result = feedback.refine(
        RefinementRequest.model_validate(
            {
                "parentDecisionRunId": parent.decision_run_id,
                "feedback": {
                    "kind": "session_refinement",
                    "targetType": "result_relevance",
                    "targetId": "ranked-list",
                    "feedbackType": "change_dish",
                },
                "contextPatch": {"query": "cơm tấm"},
            }
        )
    )

    assert result.search_context["mode"] == "direct"
    assert result.search_context["query"] == "cơm tấm"
    assert all(
        any("cơm tấm" in dish.name.lower() for dish in item.restaurant.matching_dishes)
        for item in result.items
        if item.restaurant.matching_dishes
    )


def test_correction_stays_pending_and_does_not_edit_restaurant(services):
    connection, recommendation, feedback = services
    parent = recommendation.recommend_with_metadata(_context())
    restaurant_id = parent.items[0].restaurant.id
    before = dict(
        connection.execute(
            "SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
    )

    receipt = feedback.submit_correction(
        FeedbackCreateRequest.model_validate(
            {
                "decisionRunId": parent.decision_run_id,
                "feedback": {
                    "kind": "data_correction",
                    "targetType": "location",
                    "targetId": restaurant_id,
                    "feedbackType": "incorrect_location",
                    "description": "Vị trí ghim chưa đúng cổng vào.",
                },
            }
        )
    )

    assert receipt.status == "pending"
    saved = connection.execute(
        "SELECT * FROM feedback_submissions WHERE id = ?", (receipt.id,)
    ).fetchone()
    after = dict(
        connection.execute(
            "SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
    )
    assert saved["feedback_kind"] == "data_correction"
    assert saved["status"] == "pending"
    assert before == after


def test_duplicate_correction_is_rejected(services):
    _connection, recommendation, feedback = services
    parent = recommendation.recommend_with_metadata(_context())
    payload = FeedbackCreateRequest.model_validate(
        {
            "decisionRunId": parent.decision_run_id,
            "feedback": {
                "kind": "data_correction",
                "targetType": "review_warning",
                "targetId": parent.items[0].restaurant.id,
                "feedbackType": "inappropriate_review_warning",
            },
        }
    )
    feedback.submit_correction(payload)

    with pytest.raises(AppError) as exc_info:
        feedback.submit_correction(payload)
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "duplicate_feedback"


@pytest.mark.parametrize("feedback_type", ["incorrect_menu", "incorrect_price"])
def test_menu_and_price_corrections_are_pending(services, feedback_type):
    connection, recommendation, feedback = services
    parent = recommendation.recommend_with_metadata(_context())
    restaurant_id = parent.items[0].restaurant.id
    receipt = feedback.submit_correction(
        FeedbackCreateRequest.model_validate(
            {
                "decisionRunId": parent.decision_run_id,
                "feedback": {
                    "kind": "data_correction",
                    "targetType": "restaurant",
                    "targetId": restaurant_id,
                    "feedbackType": feedback_type,
                    "description": "Thông tin cần được kiểm tra lại.",
                },
            }
        )
    )
    assert receipt.status == "pending"
    assert connection.execute(
        "SELECT status FROM feedback_submissions WHERE id = ?", (receipt.id,)
    ).fetchone()["status"] == "pending"


def test_feedback_router_accepts_review_warning_as_pending(services):
    _connection, recommendation, feedback = services
    parent = recommendation.recommend_with_metadata(_context())
    restaurant_id = parent.items[0].restaurant.id
    request = FeedbackCreateRequest.model_validate(
        {
            "decisionRunId": parent.decision_run_id,
            "feedback": {
                "kind": "data_correction",
                "targetType": "review_warning",
                "targetId": restaurant_id,
                "feedbackType": "inappropriate_review_warning",
                "description": "Cần kiểm tra lại bằng chứng của cảnh báo.",
            },
        }
    )
    response = submit_feedback(request, feedback)
    assert response.status == "pending"


def test_refinement_uses_deterministic_fallback_when_agent_fails(services):
    connection, recommendation, _feedback = services
    parent = recommendation.recommend_with_metadata(_context())
    failing_recommendation = RecommendationService(
        connection=connection,
        agent=FakeRecommendationAgent(should_fail=True),
    )
    feedback = FeedbackRefinementService(
        connection=connection,
        recommendation_service=failing_recommendation,
    )

    result = feedback.refine(
        RefinementRequest.model_validate(
            {
                "parentDecisionRunId": parent.decision_run_id,
                "feedback": {
                    "kind": "session_refinement",
                    "targetType": "result_relevance",
                    "targetId": "ranked-list",
                    "feedbackType": "want_vegetarian",
                },
            }
        )
    )

    assert result.items
    row = connection.execute(
        "SELECT model_version FROM decision_runs WHERE id = ?",
        (result.decision_run_id,),
    ).fetchone()
    assert row["model_version"] == FALLBACK_MODEL_VERSION
