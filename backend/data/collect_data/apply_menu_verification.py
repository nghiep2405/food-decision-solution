from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    from data.collect_data.run_visual_ocr import _normalized_vietnamese, _stable_id
except ModuleNotFoundError:  # Support direct execution from backend/.
    from run_visual_ocr import _normalized_vietnamese, _stable_id


COLLECT_ROOT = Path(__file__).resolve().parent
MENU_ROOT = COLLECT_ROOT / "processed" / "menus"
MENU_PATH = MENU_ROOT / "normalized_menus.json"
OVERRIDE_PATH = MENU_ROOT / "menu_verification_overrides.json"
REPORT_PATH = MENU_ROOT / "menu_verification_report.json"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def apply_verification() -> dict[str, Any]:
    menus: list[dict[str, Any]] = _read(MENU_PATH)
    document: dict[str, Any] = _read(OVERRIDE_PATH)
    overrides = document["overrides"]
    branch_unverified = set(document["branch_unverified_restaurant_ids"])
    changes: list[dict[str, Any]] = []

    for menu in menus:
        restaurant_id = menu["restaurant_id"]
        override = overrides.get(restaurant_id, {})
        replacements = override.get("item_name_replacements", {})
        price_overrides = override.get("price_overrides", {})
        variant_replacements = override.get("variant_name_replacements", {})
        multiplier = override.get("price_multiplier", 1)
        verification_status = "unverified" if restaurant_id in branch_unverified else "verified"

        for item in menu["items"]:
            old_name = item["original_name"]
            new_name = replacements.get(old_name, old_name)
            if new_name != old_name:
                changes.append(
                    {
                        "restaurant_id": restaurant_id,
                        "type": "dish_name",
                        "before": old_name,
                        "after": new_name,
                    }
                )
                item["original_name"] = new_name
            normalized_from_original = _normalized_vietnamese(item["original_name"])
            if normalized_from_original != "item":
                item["normalized_name"] = normalized_from_original
            item["verification_status"] = verification_status

            replacement_variant_names = variant_replacements.get(old_name, [])
            explicit_prices = price_overrides.get(old_name, [])
            item_id = _stable_id(restaurant_id, item["original_name"])
            item["id"] = item_id
            for index, variant in enumerate(item["variants"]):
                if index < len(replacement_variant_names):
                    before = variant["name"]
                    variant["name"] = replacement_variant_names[index]
                    if before != variant["name"]:
                        changes.append(
                            {
                                "restaurant_id": restaurant_id,
                                "type": "variant_name",
                                "before": before,
                                "after": variant["name"],
                            }
                        )
                if index < len(explicit_prices):
                    before = variant.get("price")
                    variant["price"] = explicit_prices[index]
                    if before != variant["price"]:
                        changes.append(
                            {
                                "restaurant_id": restaurant_id,
                                "type": "price_override",
                                "before": before,
                                "after": variant["price"],
                            }
                        )
                if multiplier != 1:
                    multiplied = False
                    for field in ("price", "price_min", "price_max"):
                        value = variant.get(field)
                        if value is not None and 0 < value < 1000:
                            variant[field] = value * multiplier
                            multiplied = True
                    if multiplied:
                        changes.append(
                            {
                                "restaurant_id": restaurant_id,
                                "type": "price_multiplier",
                                "dish": item["original_name"],
                                "multiplier": multiplier,
                            }
                        )
                variant["currency"] = "VND"
                variant["verification_status"] = verification_status
                variant["id"] = _stable_id(item_id, variant["name"], str(index + 1))

        menu["verification_status"] = verification_status
        notes = [
            "Faculty AI visual-full OCR; representative items from one source image.",
            "Dish names and prices were visually compared with the collected image on 2026-12-10.",
            "Verification covers transcription only; current availability is not guaranteed.",
        ]
        for key in ("unit_note", "limited_source_note", "branch_note"):
            if override.get(key):
                notes.append(override[key])
        menu["notes"] = " ".join(notes)

    report = {
        "reviewed_at": document["reviewed_at"],
        "review_scope": document["review_scope"],
        "verification_meaning": document["verification_meaning"],
        "menu_count": len(menus),
        "verified_menu_count": sum(menu["verification_status"] == "verified" for menu in menus),
        "unverified_branch_menu_count": sum(
            menu["verification_status"] == "unverified" for menu in menus
        ),
        "item_count": sum(len(menu["items"]) for menu in menus),
        "change_count": len(changes),
        "changes": changes,
    }
    _write(MENU_PATH, menus)
    _write(REPORT_PATH, report)
    return report


if __name__ == "__main__":
    print(json.dumps(apply_verification(), ensure_ascii=True, indent=2))
