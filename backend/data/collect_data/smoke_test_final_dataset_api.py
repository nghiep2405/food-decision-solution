from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from app.data.database import connect_database, initialize_database
from app.data.seed_db import seed_database


BACKEND_ROOT = Path(__file__).resolve().parents[2]
COLLECT_ROOT = Path(__file__).resolve().parent
FIXTURE_ROOT = BACKEND_ROOT / "data" / "datasets" / "q1-q5-2026"
OUTPUT_PATH = COLLECT_ROOT / "processed" / "stage_7_api_smoke.json"


def _search_context(
    *, mode: str, query: str | None, lat: float, lng: float
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "mode": mode,
        "query": query,
        "searchCenter": {"lat": lat, "lng": lng},
        "searchArea": {"mode": "circle", "radiusKm": 8.0},
        "budget": {
            "mode": "perPerson",
            "amount": 150000,
            "perPersonBudget": 150000,
            "totalBudget": 300000,
        },
        "dinerCount": 2,
        "time": "lunch",
        "filters": {
            "minRating": None,
            "openNow": False,
            "sortBy": "recommended",
        },
        "consent": {
            "locationGps": False,
            "preferences": False,
            "eatingHistory": False,
        },
        "candidateSource": "local",
    }
    if mode == "recommendation":
        payload["preferences"] = {
            "cuisines": [],
            "flavors": [],
            "occasion": "group",
            "historyItems": None,
            "isColdStart": True,
        }
    return payload


def run_smoke_test() -> dict[str, Any]:
    """Exercise API route functions offline against an isolated seeded database."""

    previous_environment = dict(os.environ)
    try:
        with tempfile.TemporaryDirectory(
            prefix="food-decision-stage7-", ignore_cleanup_errors=True
        ) as temporary_directory:
            database_path = Path(temporary_directory) / "food_decision.db"
            initialize_database(database_path, reset=True)
            with connect_database(database_path) as connection:
                seed_counts = seed_database(connection, FIXTURE_ROOT)

            os.environ["FOOD_DECISION_DB_PATH"] = str(database_path)
            os.environ["RESTAURANT_PROVIDER"] = "local"
            os.environ["ENABLE_GOOGLE_PLACES"] = "false"
            os.environ["USE_FAKE_AGENT"] = "true"
            for variable in (
                "AI_API_BASE_URL",
                "AI_API_KEY",
                "FACULTY_API_BASE_URL",
                "FACULTY_API_KEY",
                "LLM_API_KEY",
                "COLAB_API_URL",
                "GOOGLE_MAPS_API_KEY",
            ):
                os.environ.pop(variable, None)

            from app.core.config import get_settings
            from app.data.contracts import SearchContext
            from app.features.menu.router import (
                get_restaurant_menu,
                list_admin_restaurants,
            )
            from app.features.recommendation.router import (
                create_recommendations_detailed,
            )
            from app.features.recommendation.service import RecommendationService
            from app.features.review_reliability.router import (
                analyze_reviews,
                get_reviews_overview,
            )
            from app.features.review_reliability.schemas import ReviewAnalyzeRequest
            from app.features.review_reliability.service import ReviewReliabilityService
            from app.main import create_app

            get_settings.cache_clear()
            paths = create_app().openapi()["paths"]

            admin = list_admin_restaurants().model_dump(by_alias=True, mode="json")
            q1_menu = get_restaurant_menu(
                "banh-mi-huynh-hoa-q1"
            ).model_dump(by_alias=True, mode="json")
            q5_menu = get_restaurant_menu("pho-le-q5").model_dump(
                by_alias=True, mode="json"
            )

            review_service = ReviewReliabilityService()
            overview_q1 = get_reviews_overview(
                "banh-mi-huynh-hoa-q1", limit=5, service=review_service
            ).model_dump(by_alias=True, mode="json")
            overview_q5 = get_reviews_overview(
                "pho-le-q5", limit=5, service=review_service
            ).model_dump(by_alias=True, mode="json")
            review_analysis = analyze_reviews(
                ReviewAnalyzeRequest(
                    restaurant_id="banh-mi-huynh-hoa-q1", method="combined"
                ),
                service=review_service,
            ).model_dump(by_alias=True, mode="json")

            recommendation_service = RecommendationService()
            direct = create_recommendations_detailed(
                SearchContext.model_validate(
                    _search_context(
                        mode="direct",
                        query="bánh mì",
                        lat=10.7715,
                        lng=106.6924,
                    )
                ),
                service=recommendation_service,
            ).model_dump(by_alias=True, mode="json")
            recommendation = create_recommendations_detailed(
                SearchContext.model_validate(
                    _search_context(
                        mode="recommendation",
                        query=None,
                        lat=10.7550,
                        lng=106.6680,
                    )
                ),
                service=recommendation_service,
            ).model_dump(by_alias=True, mode="json")
            direct_items = direct.get("items", [])
            recommendation_items = recommendation.get("items", [])

            required_paths = {
                "/api/v1/health",
                "/api/v1/admin/restaurants",
                "/api/v1/restaurants/{restaurant_id}/menu",
                "/api/v1/restaurants/{restaurant_id}/reviews/overview",
                "/api/v1/reviews/analyze",
                "/api/v1/recommendations/detailed",
            }
            checks = {
                "required_api_paths_registered": required_paths.issubset(paths),
                "admin_restaurant_count": len(admin.get("items", [])) == 20,
                "all_restaurants_have_active_menu": all(
                    item.get("hasActiveMenu") for item in admin.get("items", [])
                ),
                "q1_menu_non_empty": bool(q1_menu.get("items")),
                "q5_menu_non_empty": bool(q5_menu.get("items")),
                "q1_review_count": overview_q1.get("counts", {}).get("total") == 18,
                "q5_review_count": overview_q5.get("counts", {}).get("total") == 18,
                "review_analysis_suspicious": review_analysis.get("status")
                == "potentially_suspicious",
                "direct_result_non_empty": bool(direct_items),
                "direct_budget_summary_present": bool(
                    direct_items and direct_items[0].get("budgetSummary")
                ),
                "recommendation_result_non_empty": bool(recommendation_items),
                "direct_fallback_is_controlled": bool(
                    direct.get("metadata", {}).get("fallbackReason")
                ),
                "recommendation_fallback_is_controlled": bool(
                    recommendation.get("metadata", {}).get("fallbackReason")
                ),
            }
            report = {
                "valid": all(checks.values()),
                "execution_mode": "offline_route_service_smoke_with_controlled_fallback",
                "external_network_calls": 0,
                "seed_counts": seed_counts,
                "checks": checks,
                "evidence": {
                    "registered_path_count": len(paths),
                    "admin_restaurant_count": len(admin.get("items", [])),
                    "q1_menu_item_count": len(q1_menu.get("items", [])),
                    "q5_menu_item_count": len(q5_menu.get("items", [])),
                    "q1_review_counts": overview_q1.get("counts"),
                    "q5_review_counts": overview_q5.get("counts"),
                    "review_status": review_analysis.get("status"),
                    "review_signal_counts": review_analysis.get("signalCounts"),
                    "direct_result_count": len(direct_items),
                    "direct_top_restaurant_id": (
                        direct_items[0]["restaurant"]["id"] if direct_items else None
                    ),
                    "direct_top_budget_summary": (
                        direct_items[0].get("budgetSummary") if direct_items else None
                    ),
                    "direct_fallback_reason": direct.get("metadata", {}).get(
                        "fallbackReason"
                    ),
                    "recommendation_result_count": len(recommendation_items),
                    "recommendation_top_restaurant_id": (
                        recommendation_items[0]["restaurant"]["id"]
                        if recommendation_items
                        else None
                    ),
                    "recommendation_fallback_reason": recommendation.get(
                        "metadata", {}
                    ).get("fallbackReason"),
                },
            }
    finally:
        os.environ.clear()
        os.environ.update(previous_environment)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    result = run_smoke_test()
    print(json.dumps(result, ensure_ascii=True, indent=2))
    raise SystemExit(0 if result["valid"] else 1)
