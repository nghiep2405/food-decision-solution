from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.data.database import connect_database, resolve_database_path


COLLECT_ROOT = Path(__file__).resolve().parent
OUTPUT_PATH = COLLECT_ROOT / "processed" / "stage_7_database_validation.json"


def validate(
    database_path: str | Path | None = None,
    *,
    write_report: bool = True,
) -> dict[str, Any]:
    path = resolve_database_path(database_path)
    with connect_database(path) as connection:
        table_counts = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in (
                "restaurants",
                "restaurant_hours",
                "restaurant_tags",
                "menu_versions",
                "menu_items",
                "menu_item_variants",
                "reviews",
            )
        }
        district_counts = {
            row["district"]: row["count"]
            for row in connection.execute(
                "SELECT district, COUNT(*) AS count FROM restaurants WHERE is_active = 1 GROUP BY district"
            )
        }
        review_distribution = dict(
            connection.execute(
                "SELECT MIN(c) AS minimum, MAX(c) AS maximum FROM "
                "(SELECT COUNT(*) AS c FROM reviews GROUP BY restaurant_id)"
            ).fetchone()
        )
        invalid_active_menu_restaurants = [
            row["restaurant_id"]
            for row in connection.execute(
                """
                SELECT restaurant_id FROM menu_versions
                WHERE is_active = 1
                GROUP BY restaurant_id HAVING COUNT(*) != 1
                """
            )
        ]
        missing_active_menu_restaurants = [
            row["id"]
            for row in connection.execute(
                """
                SELECT r.id FROM restaurants r
                LEFT JOIN menu_versions mv
                  ON mv.restaurant_id = r.id AND mv.is_active = 1
                WHERE r.is_active = 1 AND mv.id IS NULL
                """
            )
        ]
        duplicate_external_ids = [
            f"{row['external_provider']}:{row['external_id']}"
            for row in connection.execute(
                """
                SELECT external_provider, external_id FROM restaurants
                GROUP BY external_provider, external_id HAVING COUNT(*) > 1
                """
            )
        ]
        invalid_coordinates = connection.execute(
            """
            SELECT COUNT(*) FROM restaurants
            WHERE latitude NOT BETWEEN -90 AND 90 OR longitude NOT BETWEEN -180 AND 180
            """
        ).fetchone()[0]
        invalid_prices = connection.execute(
            """
            SELECT COUNT(*) FROM menu_item_variants
            WHERE (price IS NOT NULL AND price < 0)
               OR (price_min IS NOT NULL AND price_min < 0)
               OR (price_max IS NOT NULL AND price_max < 0)
               OR (price_min IS NOT NULL AND price_max IS NOT NULL AND price_min > price_max)
            """
        ).fetchone()[0]
        foreign_key_errors = [list(row) for row in connection.execute("PRAGMA foreign_key_check")]

    expected_counts = {
        "restaurants": 20,
        "menu_versions": 20,
        "menu_items": 151,
        "menu_item_variants": 193,
        "reviews": 360,
    }
    errors: list[str] = []
    for table, expected in expected_counts.items():
        if table_counts[table] != expected:
            errors.append(f"{table}: expected {expected}, found {table_counts[table]}")
    if district_counts != {"Quận 1": 10, "Quận 5": 10}:
        errors.append(f"unexpected district distribution: {district_counts}")
    if review_distribution != {"minimum": 18, "maximum": 18}:
        errors.append(f"unexpected review distribution: {review_distribution}")
    if invalid_active_menu_restaurants or missing_active_menu_restaurants:
        errors.append("active menu cardinality failed")
    if duplicate_external_ids:
        errors.append("duplicate external restaurant identities found")
    if invalid_coordinates:
        errors.append("invalid coordinates found")
    if invalid_prices:
        errors.append("invalid menu prices found")
    if foreign_key_errors:
        errors.append("foreign key errors found")

    report = {
        "database_path": str(path),
        "valid": not errors,
        "table_counts": table_counts,
        "district_counts": district_counts,
        "review_distribution": review_distribution,
        "invalid_active_menu_restaurant_ids": invalid_active_menu_restaurants,
        "missing_active_menu_restaurant_ids": missing_active_menu_restaurants,
        "duplicate_external_ids": duplicate_external_ids,
        "invalid_coordinate_count": invalid_coordinates,
        "invalid_price_count": invalid_prices,
        "foreign_key_errors": foreign_key_errors,
        "errors": errors,
    }
    if write_report:
        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return report


if __name__ == "__main__":
    report = validate()
    print(json.dumps(report, ensure_ascii=True, indent=2))
    raise SystemExit(0 if report["valid"] else 1)
