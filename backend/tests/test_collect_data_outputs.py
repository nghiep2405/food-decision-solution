from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path

from app.data.database import connect_database, initialize_database
from app.data.seed_db import seed_database

from data.collect_data.validate_menu_assets import validate as validate_menu_assets
from data.collect_data.validate_review_fixtures import REQUIRED_FLAGS, validate as validate_reviews
from data.collect_data.validate_seeded_dataset import validate as validate_seeded_dataset


COLLECT_DIR = Path(__file__).resolve().parents[1] / "data" / "collect_data"


def _read_json(name: str) -> dict:
    return json.loads((COLLECT_DIR / name).read_text(encoding="utf-8"))


def test_stage_1_candidates_have_balanced_district_sources_and_unique_ids() -> None:
    document = _read_json("q1_q5_osm_candidates_raw.json")
    candidates = document["candidates"]
    metadata = document["metadata"]

    assert len(candidates) >= 60
    assert len({candidate["external_id"] for candidate in candidates}) == len(candidates)
    assert metadata["candidate_count"] == len(candidates)
    assert sum(metadata["counts_by_district"].values()) == len(candidates)
    assert metadata["counts_by_district"]["Quận 1"] >= 30
    assert metadata["counts_by_district"]["Quận 5"] >= 30
    assert all(candidate["district"] in {"Quận 1", "Quận 5"} for candidate in candidates)
    assert all(candidate["name"].strip() for candidate in candidates)
    assert all(candidate["osm_url"].startswith("https://www.openstreetmap.org/") for candidate in candidates)

    for relative_path in metadata["raw_tile_files"]:
        assert (COLLECT_DIR / relative_path).is_file()


def test_stage_2_shortlist_is_exactly_ten_per_district_and_requires_review() -> None:
    document = _read_json("shortlist_20.json")
    restaurants = document["restaurants"]

    assert document["metadata"]["status"] == "needs_user_review"
    assert len(restaurants) == 20
    assert sum(item["district"] == "Quận 1" for item in restaurants) == 10
    assert sum(item["district"] == "Quận 5" for item in restaurants) == 10
    assert len({item["restaurant_id"] for item in restaurants}) == 20
    assert len({(item["osm_type"], item["osm_id"]) for item in restaurants}) == 20
    assert all(item["review_status"] == "needs_user_review" for item in restaurants)
    assert all(item["data_status"] in {"partial", "unverified"} for item in restaurants)
    assert all(item["data_status"] != "verified" for item in restaurants)
    assert sum(bool(item["official_url"]) for item in restaurants) >= 15
    names = {item["name"] for item in restaurants}
    assert "Bún Mắm Cô Bình" not in names
    assert "Hủ tiếu mì Thuận Lợi" not in names
    assert "Nhà Hàng Ái Huê" in names
    assert "Lotteria Nguyễn Tri Phương" in names


def test_manifest_matches_shortlist() -> None:
    shortlist = _read_json("shortlist_20.json")["restaurants"]
    with (COLLECT_DIR / "restaurant_collection_manifest.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        manifest = list(csv.DictReader(stream))

    assert len(manifest) == len(shortlist)
    assert {item["restaurant_id"] for item in manifest} == {
        item["restaurant_id"] for item in shortlist
    }
    assert all(item["menu_permission_status"] == "not_checked" for item in manifest)


def test_stage_3_normalized_restaurants_follow_schema_rules() -> None:
    restaurants = _read_json("processed/restaurants.json")
    allowed_tag_types = {"cuisine", "flavor", "dish_category", "occasion", "diet"}

    assert len(restaurants) == 20
    assert len({item["id"] for item in restaurants}) == 20
    assert len({(item["external_provider"], item["external_id"]) for item in restaurants}) == 20
    assert sum(item["district"] == "Quận 1" for item in restaurants) == 10
    assert sum(item["district"] == "Quận 5" for item in restaurants) == 10
    assert all(item["city"] == "TP. Hồ Chí Minh" for item in restaurants)
    assert all(item["external_provider"] == "osm" for item in restaurants)
    assert all(item["source_name"] == "OpenStreetMap contributors" for item in restaurants)
    assert all(item["data_status"] == "partial" for item in restaurants)
    assert all(item["rating"] is None for item in restaurants)
    assert all(item["review_count"] is None for item in restaurants)
    assert all(item["price_level"] is None for item in restaurants)
    assert all(len(item["hours"]) == 7 for item in restaurants)
    assert all({hour["weekday"] for hour in item["hours"]} == set(range(7)) for item in restaurants)
    assert all(tag["type"] in allowed_tag_types for item in restaurants for tag in item["tags"])
    assert all(0 <= tag["confidence"] <= 1 for item in restaurants for tag in item["tags"])
    assert all(
        len({(tag["type"], tag["value"]) for tag in item["tags"]}) == len(item["tags"])
        for item in restaurants
    )
    assert all(
        item["phone"] is None or re.fullmatch(r"\+84\d{8,10}", item["phone"])
        for item in restaurants
    )


def test_stage_3_restaurants_can_seed_current_sqlite_schema(tmp_path: Path) -> None:
    fixture_root = tmp_path / "fixtures"
    restaurant_dir = fixture_root / "raw" / "restaurant-sources"
    review_dir = fixture_root / "raw" / "reviews"
    menu_dir = fixture_root / "processed" / "menus"
    restaurant_dir.mkdir(parents=True)
    review_dir.mkdir(parents=True)
    menu_dir.mkdir(parents=True)

    restaurants = _read_json("processed/restaurants.json")
    (restaurant_dir / "restaurants.json").write_text(
        json.dumps(restaurants, ensure_ascii=False), encoding="utf-8"
    )
    (review_dir / "reviews.json").write_text("[]", encoding="utf-8")
    (menu_dir / "normalized_menus.json").write_text("[]", encoding="utf-8")

    database_path = tmp_path / "stage3.db"
    initialize_database(database_path, reset=True)
    with connect_database(database_path) as connection:
        first = seed_database(connection, fixture_root)
        second = seed_database(connection, fixture_root)
        restaurant_count = connection.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
        hour_count = connection.execute("SELECT COUNT(*) FROM restaurant_hours").fetchone()[0]
        tag_count = connection.execute("SELECT COUNT(*) FROM restaurant_tags").fetchone()[0]

    assert first == {"restaurants": 20, "menus": 0, "reviews": 0}
    assert second == first
    assert restaurant_count == 20
    assert hour_count == 140
    assert tag_count >= 40


def test_stage_4_menu_manifest_has_one_expected_asset_per_restaurant() -> None:
    shortlist = _read_json("shortlist_20.json")["restaurants"]
    with (COLLECT_DIR / "menu_asset_manifest.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        manifest = list(csv.DictReader(stream))

    assert len(manifest) == 20
    assert {item["restaurant_id"] for item in manifest} == {
        item["restaurant_id"] for item in shortlist
    }
    assert len({item["expected_asset_stem"] for item in manifest}) == 20
    assert sum(item["district"] == "Quận 1" for item in manifest) == 10
    assert sum(item["district"] == "Quận 5" for item in manifest) == 10
    assert all(item["collection_status"] in {"missing", "collected"} for item in manifest)
    assert all(
        item["permission_status"]
        in {"not_cleared", "cleared", "academic_reference_only"}
        for item in manifest
    )
    assert all(item["manual_check"] in {"pending", "approved"} for item in manifest)
    assert all((COLLECT_DIR / item["local_directory"]).is_dir() for item in manifest)


def test_stage_4_validator_reports_missing_assets_without_crashing() -> None:
    report = validate_menu_assets()

    assert report["summary"]["restaurant_count"] == 20
    assert report["summary"]["asset_present_count"] <= 20
    assert report["summary"]["ready_for_ocr_count"] <= report["summary"][
        "technically_valid_count"
    ]
    assert len(report["restaurants"]) == 20


def test_stage_5_normalized_menus_are_complete_and_price_safe() -> None:
    restaurants = _read_json("processed/restaurants.json")
    menus = _read_json("processed/menus/normalized_menus.json")
    restaurant_ids = {restaurant["id"] for restaurant in restaurants}

    assert len(menus) == 20
    assert {menu["restaurant_id"] for menu in menus} == restaurant_ids
    assert len({menu["id"] for menu in menus}) == 20
    assert sum(len(menu["items"]) for menu in menus) == 151
    assert sum(menu["verification_status"] == "verified" for menu in menus) == 16
    assert sum(menu["verification_status"] == "unverified" for menu in menus) == 4
    assert all(menu["source_type"] == "ocr_visual" for menu in menus)
    assert all(menu["is_active"] is True for menu in menus)
    assert all(2 <= len(menu["items"]) <= 10 for menu in menus)

    item_ids: set[str] = set()
    variant_ids: set[str] = set()
    for menu in menus:
        normalized_names: set[str] = set()
        for item in menu["items"]:
            assert item["id"] not in item_ids
            item_ids.add(item["id"])
            assert item["original_name"].strip()
            assert item["normalized_name"].strip()
            assert item["normalized_name"] not in normalized_names
            normalized_names.add(item["normalized_name"])
            assert item["verification_status"] == menu["verification_status"]
            assert item["variants"]
            for variant in item["variants"]:
                assert variant["id"] not in variant_ids
                variant_ids.add(variant["id"])
                assert variant["currency"] == "VND"
                assert variant["verification_status"] == menu["verification_status"]
                price = variant.get("price")
                price_min = variant.get("price_min")
                price_max = variant.get("price_max")
                assert price is None or 1_000 <= price <= 5_000_000
                assert price_min is None or 1_000 <= price_min <= 5_000_000
                assert price_max is None or 1_000 <= price_max <= 5_000_000
                if price_min is not None or price_max is not None:
                    assert price is None
                    assert price_min is not None and price_max is not None
                    assert price_min <= price_max
                assert price is not None or price_min is not None


def test_stage_5_restaurants_and_menus_seed_idempotently(tmp_path: Path) -> None:
    fixture_root = tmp_path / "fixtures"
    restaurant_dir = fixture_root / "raw" / "restaurant-sources"
    review_dir = fixture_root / "raw" / "reviews"
    menu_dir = fixture_root / "processed" / "menus"
    restaurant_dir.mkdir(parents=True)
    review_dir.mkdir(parents=True)
    menu_dir.mkdir(parents=True)

    (restaurant_dir / "restaurants.json").write_text(
        json.dumps(_read_json("processed/restaurants.json"), ensure_ascii=False),
        encoding="utf-8",
    )
    (menu_dir / "normalized_menus.json").write_text(
        json.dumps(_read_json("processed/menus/normalized_menus.json"), ensure_ascii=False),
        encoding="utf-8",
    )
    (review_dir / "reviews.json").write_text("[]", encoding="utf-8")

    database_path = tmp_path / "stage5.db"
    initialize_database(database_path, reset=True)
    with connect_database(database_path) as connection:
        first = seed_database(connection, fixture_root)
        second = seed_database(connection, fixture_root)
        counts = {
            "restaurants": connection.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0],
            "menus": connection.execute("SELECT COUNT(*) FROM menu_versions").fetchone()[0],
            "items": connection.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0],
            "variants": connection.execute("SELECT COUNT(*) FROM menu_item_variants").fetchone()[0],
        }
        duplicate_active = connection.execute(
            """
            SELECT COUNT(*) FROM (
              SELECT restaurant_id FROM menu_versions
              WHERE is_active = 1
              GROUP BY restaurant_id HAVING COUNT(*) > 1
            )
            """
        ).fetchone()[0]
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()

    assert first == {"restaurants": 20, "menus": 20, "reviews": 0}
    assert second == first
    assert counts["restaurants"] == 20
    assert counts["menus"] == 20
    assert counts["items"] == 151
    assert counts["variants"] >= 151
    assert duplicate_active == 0
    assert foreign_key_errors == []


def test_stage_6_review_fixture_is_balanced_and_transparently_labelled() -> None:
    reviews = _read_json("raw/reviews/reviews.json")
    manifest = _read_json("raw/reviews/review_fixture_manifest.json")
    counts = Counter(review["restaurant_id"] for review in reviews)
    restaurant_ids = {
        restaurant["id"] for restaurant in _read_json("processed/restaurants.json")
    }

    assert manifest["dataset_type"] == "synthetic_evaluation_fixture"
    assert manifest["review_count"] == 360
    assert manifest["reviews_per_restaurant"] == 18
    assert len(reviews) == 360
    assert set(counts) == restaurant_ids
    assert set(counts.values()) == {18}
    assert len({review["id"] for review in reviews}) == 360
    assert len({review["author_hash"] for review in reviews}) == 360
    assert all(review["source_name"] == "synthetic_evaluation_fixture" for review in reviews)
    assert all(review["source_url"] is None for review in reviews)
    assert all(review["external_review_id"] is None for review in reviews)
    assert all(review["data_status"] == "unverified" for review in reviews)
    assert all(review["language"] == "vi" for review in reviews)


def test_stage_6_every_restaurant_exercises_all_reliability_signals() -> None:
    report = validate_reviews()

    assert report["restaurant_count"] == 20
    assert report["review_count"] == 360
    assert report["valid_restaurant_count"] == 20
    assert report["failed_restaurant_ids"] == []
    assert set(report["required_flags"]) == REQUIRED_FLAGS
    for result in report["results"]:
        assert result["valid"] is True
        assert result["review_count"] == 18
        assert result["text_similarity_signal_count"] >= 3
        assert result["metadata_signal_count"] >= 7
        assert set(result["flag_counts"]) >= REQUIRED_FLAGS
        assert result["flag_counts"]["textRatingConflict"] >= 2
        assert result["overview_counts"]["positive"] > 0
        assert result["overview_counts"]["negative"] > 0
        assert result["overview_counts"]["suspicious"] > 0


def test_stage_6_full_dataset_seeds_idempotently(tmp_path: Path) -> None:
    fixture_root = tmp_path / "fixtures"
    restaurant_dir = fixture_root / "raw" / "restaurant-sources"
    review_dir = fixture_root / "raw" / "reviews"
    menu_dir = fixture_root / "processed" / "menus"
    restaurant_dir.mkdir(parents=True)
    review_dir.mkdir(parents=True)
    menu_dir.mkdir(parents=True)

    (restaurant_dir / "restaurants.json").write_text(
        json.dumps(_read_json("processed/restaurants.json"), ensure_ascii=False),
        encoding="utf-8",
    )
    (menu_dir / "normalized_menus.json").write_text(
        json.dumps(_read_json("processed/menus/normalized_menus.json"), ensure_ascii=False),
        encoding="utf-8",
    )
    (review_dir / "reviews.json").write_text(
        json.dumps(_read_json("raw/reviews/reviews.json"), ensure_ascii=False),
        encoding="utf-8",
    )

    database_path = tmp_path / "stage6.db"
    initialize_database(database_path, reset=True)
    with connect_database(database_path) as connection:
        first = seed_database(connection, fixture_root)
        second = seed_database(connection, fixture_root)
        review_count = connection.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
        per_restaurant = connection.execute(
            "SELECT MIN(c), MAX(c) FROM (SELECT COUNT(*) AS c FROM reviews GROUP BY restaurant_id)"
        ).fetchone()
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()

    assert first == {"restaurants": 20, "menus": 20, "reviews": 360}
    assert second == first
    assert review_count == 360
    assert tuple(per_restaurant) == (18, 18)
    assert foreign_key_errors == []


def test_stage_7_packaged_dataset_seeds_and_satisfies_database_constraints(
    tmp_path: Path,
) -> None:
    fixture_root = COLLECT_DIR.parent / "datasets" / "q1-q5-2026"
    database_path = tmp_path / "stage7.db"

    initialize_database(database_path, reset=True)
    with connect_database(database_path) as connection:
        first = seed_database(connection, fixture_root)
        second = seed_database(connection, fixture_root)

    report = validate_seeded_dataset(database_path, write_report=False)

    assert first == {"restaurants": 20, "menus": 20, "reviews": 360}
    assert second == first
    assert report["valid"] is True
    assert report["district_counts"] == {"Quận 1": 10, "Quận 5": 10}
    assert report["table_counts"]["menu_items"] == 151
    assert report["table_counts"]["menu_item_variants"] == 193
    assert report["foreign_key_errors"] == []

