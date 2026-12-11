from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError


COLLECT_DIR = Path(__file__).resolve().parent
MANIFEST_PATH = COLLECT_DIR / "menu_asset_manifest.csv"
OUTPUT_PATH = COLLECT_DIR / "processed" / "menu_asset_validation.json"
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_IMAGE_SIZE = 10 * 1024 * 1024
MIN_SHORT_SIDE = 720
OCR_PERMISSION_STATUSES = {"cleared", "academic_reference_only"}


def _read_manifest() -> list[dict[str, str]]:
    with MANIFEST_PATH.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _find_asset(row: dict[str, str]) -> tuple[Path | None, list[str]]:
    directory = COLLECT_DIR / row["local_directory"]
    matches = [
        path
        for path in directory.glob(f"{row['expected_asset_stem']}.*")
        if path.suffix.lower() in ALLOWED_EXTENSIONS
    ]
    matches.sort()
    if len(matches) == 1:
        return matches[0], []
    if not matches:
        return None, ["missing_asset"]
    return None, ["multiple_assets_for_one_menu_page"]


def _inspect_image(path: Path) -> tuple[dict[str, Any], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    size_bytes = path.stat().st_size
    if size_bytes > MAX_IMAGE_SIZE:
        errors.append("image_exceeds_10_mb")

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    image_format: str | None = None
    width: int | None = None
    height: int | None = None
    try:
        with Image.open(path) as image:
            image_format = image.format
            width, height = image.size
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError):
        errors.append("unreadable_or_invalid_image")

    if image_format and image_format not in ALLOWED_FORMATS:
        errors.append("unsupported_image_format")
    if width and height and min(width, height) < MIN_SHORT_SIDE:
        warnings.append("short_side_below_720_px_review_readability")

    return {
        "path": path.relative_to(COLLECT_DIR).as_posix(),
        "size_bytes": size_bytes,
        "format": image_format,
        "width": width,
        "height": height,
        "sha256": digest,
    }, errors, warnings


def validate() -> dict[str, Any]:
    rows = _read_manifest()
    results: list[dict[str, Any]] = []
    checksum_to_ids: dict[str, list[str]] = defaultdict(list)

    for row in rows:
        asset_path, lookup_errors = _find_asset(row)
        errors = list(lookup_errors)
        warnings: list[str] = []
        asset: dict[str, Any] | None = None
        if asset_path:
            asset, image_errors, warnings = _inspect_image(asset_path)
            errors.extend(image_errors)
            checksum_to_ids[asset["sha256"]].append(row["restaurant_id"])

        if row["permission_status"] == "academic_reference_only":
            warnings.append("academic_use_only_do_not_redistribute")
        elif row["permission_status"] != "cleared":
            warnings.append("permission_not_cleared")
        if row["manual_check"] != "approved":
            warnings.append("manual_menu_check_pending")

        results.append(
            {
                "restaurant_id": row["restaurant_id"],
                "name": row["name"],
                "district": row["district"],
                "source_status": row["source_status"],
                "permission_status": row["permission_status"],
                "asset": asset,
                "errors": sorted(set(errors)),
                "warnings": sorted(set(warnings)),
            }
        )

    duplicate_checksums = {
        checksum: ids for checksum, ids in checksum_to_ids.items() if len(ids) > 1
    }
    for result in results:
        asset = result["asset"]
        if asset and asset["sha256"] in duplicate_checksums:
            result["errors"].append("duplicate_image_checksum")
            result["errors"].sort()

    counts_by_source_status = dict(Counter(row["source_status"] for row in rows))
    present_count = sum(result["asset"] is not None for result in results)
    valid_count = sum(
        result["asset"] is not None and not result["errors"] for result in results
    )
    ready_count = sum(
        result["asset"] is not None
        and not result["errors"]
        and result["permission_status"] in OCR_PERMISSION_STATUSES
        and "manual_menu_check_pending" not in result["warnings"]
        for result in results
    )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "manifest": MANIFEST_PATH.name,
        "rules": {
            "one_image_per_restaurant": True,
            "allowed_formats": sorted(ALLOWED_FORMATS),
            "maximum_size_bytes": MAX_IMAGE_SIZE,
            "recommended_minimum_short_side_pixels": MIN_SHORT_SIDE,
            "ocr_permission_statuses": sorted(OCR_PERMISSION_STATUSES),
        },
        "summary": {
            "restaurant_count": len(rows),
            "asset_present_count": present_count,
            "technically_valid_count": valid_count,
            "ready_for_ocr_count": ready_count,
            "distribution_cleared_count": sum(
                result["permission_status"] == "cleared" for result in results
            ),
            "missing_count": len(rows) - present_count,
            "counts_by_source_status": counts_by_source_status,
            "duplicate_checksum_count": len(duplicate_checksums),
        },
        "duplicate_checksums": duplicate_checksums,
        "restaurants": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate the one-page menu assets collected for Stage 4."
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return exit code 1 until all 20 assets are valid, permitted and manually approved.",
    )
    args = parser.parse_args()

    report = validate()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    summary = report["summary"]
    print(
        "Menu assets: "
        f"present={summary['asset_present_count']}/{summary['restaurant_count']}, "
        f"valid={summary['technically_valid_count']}, "
        f"ready_for_ocr={summary['ready_for_ocr_count']}"
    )
    if args.strict and summary["ready_for_ocr_count"] != summary["restaurant_count"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

