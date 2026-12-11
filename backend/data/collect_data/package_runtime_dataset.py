from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any


BACKEND_ROOT = Path(__file__).resolve().parents[2]
COLLECT_ROOT = Path(__file__).resolve().parent
DATASET_ROOT = BACKEND_ROOT / "data" / "datasets" / "q1-q5-2026"
FILES = {
    "restaurants": (
        COLLECT_ROOT / "processed" / "restaurants.json",
        DATASET_ROOT / "raw" / "restaurant-sources" / "restaurants.json",
    ),
    "menus": (
        COLLECT_ROOT / "processed" / "menus" / "normalized_menus.json",
        DATASET_ROOT / "processed" / "menus" / "normalized_menus.json",
    ),
    "reviews": (
        COLLECT_ROOT / "raw" / "reviews" / "reviews.json",
        DATASET_ROOT / "raw" / "reviews" / "reviews.json",
    ),
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def package() -> dict[str, Any]:
    payloads = {name: _read(source) for name, (source, _) in FILES.items()}
    restaurants = payloads["restaurants"]
    menus = payloads["menus"]
    reviews = payloads["reviews"]
    restaurant_ids = {restaurant["id"] for restaurant in restaurants}

    if len(restaurants) != 20 or len(menus) != 20 or len(reviews) != 360:
        raise ValueError("Dataset must contain 20 restaurants, 20 menus and 360 reviews")
    if {menu["restaurant_id"] for menu in menus} != restaurant_ids:
        raise ValueError("Menu restaurant references do not match restaurant dataset")
    if {review["restaurant_id"] for review in reviews} != restaurant_ids:
        raise ValueError("Review restaurant references do not match restaurant dataset")

    for name, (_, destination) in FILES.items():
        _write(destination, payloads[name])

    district_counts = Counter(restaurant["district"] for restaurant in restaurants)
    review_counts = Counter(review["restaurant_id"] for review in reviews)
    manifest = {
        "dataset_id": "q1-q5-2026",
        "packaged_at": "2026-12-11T00:00:00Z",
        "scope": "20 restaurants in District 1 and District 5, Ho Chi Minh City",
        "counts": {
            "restaurants": len(restaurants),
            "district_1_restaurants": district_counts["Quận 1"],
            "district_5_restaurants": district_counts["Quận 5"],
            "menus": len(menus),
            "menu_items": sum(len(menu["items"]) for menu in menus),
            "menu_variants": sum(
                len(item["variants"])
                for menu in menus
                for item in menu["items"]
            ),
            "verified_menus": sum(
                menu["verification_status"] == "verified" for menu in menus
            ),
            "unverified_menus": sum(
                menu["verification_status"] == "unverified" for menu in menus
            ),
            "reviews": len(reviews),
            "minimum_reviews_per_restaurant": min(review_counts.values()),
            "maximum_reviews_per_restaurant": max(review_counts.values()),
        },
        "provenance": {
            "restaurants": "OpenStreetMap-derived records with source URLs and ODbL attribution",
            "menus": "Faculty AI visual OCR outputs with stored raw responses and verification overrides",
            "reviews": "synthetic_evaluation_fixture for Review Reliability testing and demo only",
        },
        "review_usage_rule": (
            "Review records are not real customer statements and must not be used to make claims "
            "about the listed restaurants."
        ),
        "known_limitations": [
            "The dataset covers only 10 restaurants per district and is not statistically representative.",
            "Four menu images are not confirmed for the exact selected branch.",
            "Menu prices and availability may change after the collection date.",
            "Review records are evaluation fixtures, not real customer reviews.",
            "Ratings and review counts remain null because no permitted real source was collected.",
        ],
        "files": {},
    }
    for name, (_, destination) in FILES.items():
        manifest["files"][name] = {
            "path": destination.relative_to(DATASET_ROOT).as_posix(),
            "sha256": _sha256(destination),
        }
    _write(DATASET_ROOT / "dataset_manifest.json", manifest)
    return manifest


if __name__ == "__main__":
    manifest = package()
    print(json.dumps(manifest["counts"], ensure_ascii=True, indent=2))
