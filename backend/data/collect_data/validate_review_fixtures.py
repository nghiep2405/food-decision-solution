from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app.features.review_reliability.algorithm import (
    build_review_overview_groups,
    detect_metadata_anomalies,
    detect_text_similarity,
)


COLLECT_ROOT = Path(__file__).resolve().parent
REVIEWS_PATH = COLLECT_ROOT / "raw" / "reviews" / "reviews.json"
MANIFEST_PATH = COLLECT_ROOT / "raw" / "reviews" / "review_fixture_manifest.json"
OUTPUT_PATH = COLLECT_ROOT / "processed" / "reviews" / "review_reliability_validation.json"
REQUIRED_FLAGS = {
    "duplicateContent",
    "textRatingConflict",
    "postingBurst",
    "extremeRating",
    "metadataOutlier",
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _record(row: dict[str, Any]) -> SimpleNamespace:
    created_at = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
    return SimpleNamespace(
        id=row["id"],
        restaurant_id=row["restaurant_id"],
        rating=row["rating"],
        text=row["text"],
        created_at=created_at,
        author_hash=row["author_hash"],
        author_review_count=row["author_review_count"],
        helpful_count=row["helpful_count"],
    )


def validate() -> dict[str, Any]:
    rows = _read(REVIEWS_PATH)
    manifest = _read(MANIFEST_PATH)
    grouped: dict[str, list[SimpleNamespace]] = defaultdict(list)
    for row in rows:
        grouped[row["restaurant_id"]].append(_record(row))

    results: list[dict[str, Any]] = []
    failed_restaurants: list[str] = []
    for restaurant_id, reviews in sorted(grouped.items()):
        text_signals = detect_text_similarity(reviews)
        metadata_signals = detect_metadata_anomalies(reviews)
        signals = text_signals + metadata_signals
        flag_counts = Counter(flag for signal in signals for flag in signal.get("flags", []))
        overview = build_review_overview_groups(reviews, signals, max_items=5)
        missing_flags = sorted(REQUIRED_FLAGS - set(flag_counts))
        valid = (
            len(reviews) == manifest["reviews_per_restaurant"]
            and not missing_flags
            and overview["counts"]["positive"] > 0
            and overview["counts"]["negative"] > 0
            and overview["counts"]["suspicious"] > 0
        )
        if not valid:
            failed_restaurants.append(restaurant_id)
        results.append(
            {
                "restaurant_id": restaurant_id,
                "review_count": len(reviews),
                "text_similarity_signal_count": len(text_signals),
                "metadata_signal_count": len(metadata_signals),
                "flag_counts": dict(sorted(flag_counts.items())),
                "missing_required_flags": missing_flags,
                "overview_counts": overview["counts"],
                "valid": valid,
            }
        )

    report = {
        "dataset_type": manifest["dataset_type"],
        "restaurant_count": len(grouped),
        "review_count": len(rows),
        "required_flags": sorted(REQUIRED_FLAGS),
        "valid_restaurant_count": sum(result["valid"] for result in results),
        "failed_restaurant_ids": failed_restaurants,
        "results": results,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    report = validate()
    print(
        json.dumps(
            {key: value for key, value in report.items() if key != "results"},
            ensure_ascii=True,
            indent=2,
        )
    )
    raise SystemExit(1 if report["failed_restaurant_ids"] else 0)
