from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from app.data.database import connect_database, initialize_database
from app.data.seed_db import seed_database
from app.features.review_reliability.schemas import ReviewAnalyzeRequest
from app.features.review_reliability.service import ReviewReliabilityService


COLLECT_ROOT = Path(__file__).resolve().parent
OUTPUT_PATH = COLLECT_ROOT / "processed" / "reviews" / "review_service_smoke.json"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_fixture_root(root: Path) -> None:
    restaurant_dir = root / "raw" / "restaurant-sources"
    review_dir = root / "raw" / "reviews"
    menu_dir = root / "processed" / "menus"
    restaurant_dir.mkdir(parents=True)
    review_dir.mkdir(parents=True)
    menu_dir.mkdir(parents=True)
    (restaurant_dir / "restaurants.json").write_text(
        json.dumps(_read(COLLECT_ROOT / "processed" / "restaurants.json"), ensure_ascii=False),
        encoding="utf-8",
    )
    (review_dir / "reviews.json").write_text(
        json.dumps(_read(COLLECT_ROOT / "raw" / "reviews" / "reviews.json"), ensure_ascii=False),
        encoding="utf-8",
    )
    (menu_dir / "normalized_menus.json").write_text(
        json.dumps(
            _read(COLLECT_ROOT / "processed" / "menus" / "normalized_menus.json"),
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def run() -> dict[str, Any]:
    previous_database = os.environ.get("FOOD_DECISION_DB_PATH")
    previous_fake_agent = os.environ.get("USE_FAKE_AGENT")
    try:
        with tempfile.TemporaryDirectory(
            prefix="food-decision-stage6-", ignore_cleanup_errors=True
        ) as temp:
            temp_root = Path(temp)
            fixture_root = temp_root / "fixtures"
            database_path = temp_root / "stage6.db"
            _write_fixture_root(fixture_root)
            initialize_database(database_path, reset=True)
            with connect_database(database_path) as connection:
                seed_counts = seed_database(connection, fixture_root)

            os.environ["FOOD_DECISION_DB_PATH"] = str(database_path)
            os.environ["USE_FAKE_AGENT"] = "true"
            service = ReviewReliabilityService()
            restaurant_ids = [
                restaurant["id"]
                for restaurant in _read(COLLECT_ROOT / "processed" / "restaurants.json")
            ]
            results: list[dict[str, Any]] = []
            for restaurant_id in restaurant_ids:
                analysis = service.analyze(
                    ReviewAnalyzeRequest(restaurant_id=restaurant_id, method="combined")
                )
                overview = service.get_overview(restaurant_id, limit=5)
                results.append(
                    {
                        "restaurant_id": restaurant_id,
                        "status": analysis.status,
                        "risk_level": analysis.risk_level,
                        "evidence_status": analysis.evidence_status,
                        "analyzed_count": analysis.analyzed_count,
                        "signal_counts": analysis.signal_counts,
                        "overview_counts": overview.counts.model_dump(mode="json"),
                    }
                )

        report = {
            "seed_counts": seed_counts,
            "restaurant_count": len(results),
            "potentially_suspicious_count": sum(
                result["status"] == "potentially_suspicious" for result in results
            ),
            "sufficient_evidence_count": sum(
                str(result["evidence_status"]) in {"sufficient", "EvidenceStatus.SUFFICIENT"}
                for result in results
            ),
            "results": results,
        }
        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
        return report
    finally:
        if previous_database is None:
            os.environ.pop("FOOD_DECISION_DB_PATH", None)
        else:
            os.environ["FOOD_DECISION_DB_PATH"] = previous_database
        if previous_fake_agent is None:
            os.environ.pop("USE_FAKE_AGENT", None)
        else:
            os.environ["USE_FAKE_AGENT"] = previous_fake_agent


if __name__ == "__main__":
    report = run()
    print(
        json.dumps(
            {key: value for key, value in report.items() if key != "results"},
            ensure_ascii=True,
            indent=2,
        )
    )
    valid = (
        report["restaurant_count"] == 20
        and report["potentially_suspicious_count"] == 20
        and report["sufficient_evidence_count"] == 20
    )
    raise SystemExit(0 if valid else 1)
