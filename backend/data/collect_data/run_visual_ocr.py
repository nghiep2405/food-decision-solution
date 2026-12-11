from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image

from app.features.menu.ocr_service import VISUAL_PROMPT_VERSION, extract_menu_visual


BACKEND_ROOT = Path(__file__).resolve().parents[2]
COLLECT_ROOT = Path(__file__).resolve().parent
MANIFEST_PATH = COLLECT_ROOT / "menu_asset_manifest.csv"
OUTPUT_ROOT = COLLECT_ROOT / "processed" / "menus"
RUN_ROOT = OUTPUT_ROOT / "ocr_runs"
PREPROCESSED_ROOT = COLLECT_ROOT / "processed" / "menu_assets_for_ocr"
AGGREGATE_PATH = OUTPUT_ROOT / "normalized_menus.json"
RUN_SUMMARY_PATH = OUTPUT_ROOT / "visual_ocr_run_summary.json"
COLLECTED_AT = "2026-12-10T00:00:00Z"


def _batch_prompt_version(maximum_items: int) -> str:
    return f"{VISUAL_PROMPT_VERSION}-representative-max{maximum_items}"


def _load_local_env() -> None:
    """Load backend/.env without logging secrets or overriding the shell."""
    path = BACKEND_ROOT / ".env"
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def _slug(value: str) -> str:
    normalized = unicodedata.normalize("NFD", value.replace("Đ", "D").replace("đ", "d"))
    ascii_text = "".join(character for character in normalized if unicodedata.category(character) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-") or "item"


def _normalized_vietnamese(value: str) -> str:
    return _slug(value).replace("-", " ")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_manifest() -> list[dict[str, str]]:
    with MANIFEST_PATH.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 20:
        raise ValueError(f"Expected 20 menu manifest rows, found {len(rows)}")
    return rows


def _find_asset(row: dict[str, str]) -> Path:
    directory = COLLECT_ROOT / row["local_directory"]
    matches = [path for path in directory.glob(f"{row['expected_asset_stem']}.*") if path.is_file()]
    if len(matches) != 1:
        raise ValueError(
            f"{row['restaurant_id']}: expected one asset for {row['expected_asset_stem']}, found {len(matches)}"
        )
    return matches[0]


def _prepare_visual_full_asset(source: Path, restaurant_id: str) -> Path:
    """Re-encode the full image for transport; never crop or overwrite the source."""
    destination = PREPROCESSED_ROOT / f"{restaurant_id}__visual-full.jpg"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as image:
        image = image.convert("RGB")
        image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        image.save(destination, format="JPEG", quality=85, optimize=True)
    return destination


def _priced(item: dict[str, Any]) -> bool:
    for variant in item.get("variants", []):
        if variant.get("price") is not None:
            return True
        price_range = variant.get("priceRange")
        if isinstance(price_range, dict) and price_range.get("min") is not None:
            return True
    return False


def _select_representative_items(items: list[dict[str, Any]], maximum: int) -> list[dict[str, Any]]:
    priced_items = [item for item in items if _priced(item)]
    other_items = [item for item in items if not _priced(item)]
    return (priced_items + other_items)[:maximum]


def _stable_id(prefix: str, *values: str) -> str:
    base = "-".join(_slug(value) for value in values if value)
    digest = hashlib.sha1("|".join(values).encode("utf-8")).hexdigest()[:8]
    return f"{prefix}-{base[:70]}-{digest}"


def _to_seed_menu(
    menu_contract: dict[str, Any],
    restaurant_id: str,
    maximum_items: int,
) -> tuple[dict[str, Any], list[str]]:
    selected = _select_representative_items(menu_contract.get("items", []), maximum_items)
    issues: list[str] = []
    menu_items: list[dict[str, Any]] = []

    seen_names: set[str] = set()
    for item in selected:
        original_name = " ".join(str(item.get("name") or "").split())
        if not original_name:
            continue
        model_normalized_name = " ".join(str(item.get("normalizedName") or "").split())
        normalized_name = _normalized_vietnamese(model_normalized_name or original_name)
        if normalized_name in seen_names:
            issues.append(f"duplicate dish skipped: {original_name}")
            continue
        seen_names.add(normalized_name)
        item_id = _stable_id(restaurant_id, original_name)
        variants: list[dict[str, Any]] = []
        for index, variant in enumerate(item.get("variants", []), start=1):
            price = variant.get("price")
            price_range = variant.get("priceRange") or {}
            price_min = price_range.get("min")
            price_max = price_range.get("max")
            for label, value in (("price", price), ("price_min", price_min), ("price_max", price_max)):
                if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
                    issues.append(f"{original_name}: invalid {label}={value!r}")
            numeric_values = [value for value in (price, price_min, price_max) if isinstance(value, int)]
            if any(0 < value < 1000 for value in numeric_values):
                issues.append(f"{original_name}: suspicious price below 1,000 VND")
            if any(value > 5_000_000 for value in numeric_values):
                issues.append(f"{original_name}: suspicious price above 5,000,000 VND")
            variant_name = " ".join(str(variant.get("name") or "Mặc định").split())
            variants.append(
                {
                    "id": _stable_id(item_id, variant_name, str(index)),
                    "name": variant_name,
                    "price": price,
                    "price_min": price_min,
                    "price_max": price_max,
                    "currency": "VND",
                    "confidence": variant.get("confidence"),
                    "verification_status": "unverified",
                }
            )
        if not variants:
            variants.append(
                {
                    "id": _stable_id(item_id, "mac dinh", "1"),
                    "name": "Mặc định",
                    "price": None,
                    "price_min": None,
                    "price_max": None,
                    "currency": "VND",
                    "confidence": None,
                    "verification_status": "unverified",
                }
            )
        menu_items.append(
            {
                "id": item_id,
                "category": item.get("category"),
                "original_name": original_name,
                "normalized_name": normalized_name,
                "description": item.get("description"),
                "availability": item.get("availability", "unknown"),
                "confidence": item.get("confidence"),
                "verification_status": "unverified",
                "source_line": None,
                "variants": variants,
            }
        )

    if len(menu_items) < 5:
        issues.append(f"only {len(menu_items)} representative items extracted; target is 5-10")
    if not any(_priced(item) for item in selected):
        issues.append("no numeric price extracted")

    confidences = [item["confidence"] for item in menu_items if isinstance(item.get("confidence"), (int, float))]
    menu_id = f"menu-{restaurant_id}-2026-12-10-v1"
    return (
        {
            "id": menu_id,
            "restaurant_id": restaurant_id,
            "source_type": "ocr_visual",
            "verification_status": "unverified",
            "confidence": round(sum(confidences) / len(confidences), 4) if confidences else None,
            "effective_at": COLLECTED_AT,
            "created_at": COLLECTED_AT,
            "is_active": True,
            "notes": (
                "Faculty AI visual-full OCR. Representative items only; "
                "requires human comparison with the source image before verified."
            ),
            "items": menu_items,
        },
        issues,
    )


def _contract_path(restaurant_id: str) -> Path:
    return RUN_ROOT / restaurant_id / "normalized_contract.json"


def _metadata_path(restaurant_id: str) -> Path:
    return RUN_ROOT / restaurant_id / "run_metadata.json"


def _can_resume(restaurant_id: str, checksum: str, model: str) -> bool:
    contract_path = _contract_path(restaurant_id)
    metadata_path = _metadata_path(restaurant_id)
    if not contract_path.is_file() or not metadata_path.is_file():
        return False
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    return (
        metadata.get("status") == "success"
        and metadata.get("asset_sha256") == checksum
        and metadata.get("model") == model
        and (
            metadata.get("prompt_version") == VISUAL_PROMPT_VERSION
            or str(metadata.get("prompt_version", "")).startswith(
                f"{VISUAL_PROMPT_VERSION}-representative-max"
            )
        )
    )


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _run_one(row: dict[str, str], maximum_items: int, force: bool) -> dict[str, Any]:
    restaurant_id = row["restaurant_id"]
    asset_path = _find_asset(row)
    checksum = _sha256(asset_path)
    model = os.environ["FACULTY_AI_MODEL"]
    run_directory = RUN_ROOT / restaurant_id
    run_directory.mkdir(parents=True, exist_ok=True)

    if not force and _can_resume(restaurant_id, checksum, model):
        contract = json.loads(_contract_path(restaurant_id).read_text(encoding="utf-8"))
        menu, issues = _to_seed_menu(contract, restaurant_id, maximum_items)
        return {
            "restaurant_id": restaurant_id,
            "status": "resumed",
            "latency_ms": json.loads(_metadata_path(restaurant_id).read_text(encoding="utf-8")).get("latency_ms"),
            "extracted_item_count": len(contract.get("items", [])),
            "selected_item_count": len(menu["items"]),
            "issues": issues,
            "menu": menu,
        }

    started = time.perf_counter()
    capture: dict[str, Any] = {}
    try:
        submitted_asset = _prepare_visual_full_asset(asset_path, restaurant_id)
        menu_contract = extract_menu_visual(
            submitted_asset.read_bytes(),
            restaurant_id=restaurant_id,
            menu_version_id=f"menu-{restaurant_id}-2026-12-10-v1",
            capture=capture,
            timeout_seconds=120.0,
            max_items=maximum_items,
        ).model_dump(mode="json", by_alias=True)
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        metadata = {
            "restaurant_id": restaurant_id,
            "asset_path": asset_path.relative_to(COLLECT_ROOT).as_posix(),
            "asset_sha256": checksum,
            "submitted_asset_path": submitted_asset.relative_to(COLLECT_ROOT).as_posix(),
            "submitted_asset_sha256": _sha256(submitted_asset),
            "preprocessing": "full-image JPEG quality 85; maximum 1600x1600; no crop",
            "method": "visual-full",
            "model": model,
            "prompt_version": _batch_prompt_version(maximum_items),
            "run_at": datetime.now(timezone.utc).isoformat(),
            "latency_ms": latency_ms,
            "status": "success",
        }
        _write_json(run_directory / "raw_response.json", capture.get("raw_response"))
        _write_json(run_directory / "structured_output.json", capture.get("structured"))
        _write_json(_contract_path(restaurant_id), menu_contract)
        _write_json(_metadata_path(restaurant_id), metadata)
        menu, issues = _to_seed_menu(menu_contract, restaurant_id, maximum_items)
        return {
            "restaurant_id": restaurant_id,
            "status": "success",
            "latency_ms": latency_ms,
            "extracted_item_count": len(menu_contract.get("items", [])),
            "selected_item_count": len(menu["items"]),
            "issues": issues,
            "menu": menu,
        }
    except Exception as error:  # Preserve per-restaurant error and continue the batch.
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        metadata = {
            "restaurant_id": restaurant_id,
            "asset_path": asset_path.relative_to(COLLECT_ROOT).as_posix(),
            "asset_sha256": checksum,
            "method": "visual-full",
            "model": model,
            "prompt_version": _batch_prompt_version(maximum_items),
            "run_at": datetime.now(timezone.utc).isoformat(),
            "latency_ms": latency_ms,
            "status": "failed",
            "error_type": type(error).__name__,
            "error": str(error),
        }
        _write_json(_metadata_path(restaurant_id), metadata)
        return {
            "restaurant_id": restaurant_id,
            "status": "failed",
            "latency_ms": latency_ms,
            "extracted_item_count": 0,
            "selected_item_count": 0,
            "issues": [f"{type(error).__name__}: {error}"],
            "menu": None,
        }


def run_batch(
    restaurant_ids: set[str] | None = None,
    maximum_items: int = 10,
    force: bool = False,
) -> dict[str, Any]:
    _load_local_env()
    required = ("FACULTY_AI_API_URL", "FACULTY_AI_API_KEY", "FACULTY_AI_MODEL")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise ValueError(f"Missing Faculty AI configuration: {', '.join(missing)}")

    rows = _read_manifest()
    if restaurant_ids:
        rows = [row for row in rows if row["restaurant_id"] in restaurant_ids]
        missing_ids = restaurant_ids - {row["restaurant_id"] for row in rows}
        if missing_ids:
            raise ValueError(f"Unknown restaurant ids: {', '.join(sorted(missing_ids))}")

    results: list[dict[str, Any]] = []
    for index, row in enumerate(rows, start=1):
        print(f"[{index}/{len(rows)}] {row['restaurant_id']}", flush=True)
        result = _run_one(row, maximum_items, force)
        results.append(result)
        print(
            f"  {result['status']}: extracted={result['extracted_item_count']} "
            f"selected={result['selected_item_count']} latency_ms={result['latency_ms']}",
            flush=True,
        )

    menus = [result["menu"] for result in results if result["menu"] is not None]
    menus.sort(key=lambda item: item["restaurant_id"])
    _write_json(AGGREGATE_PATH, menus)
    summary = {
        "method": "visual-full",
        "model": os.environ["FACULTY_AI_MODEL"],
        "prompt_version": _batch_prompt_version(maximum_items),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "requested_count": len(rows),
        "successful_count": sum(result["status"] in {"success", "resumed"} for result in results),
        "failed_count": sum(result["status"] == "failed" for result in results),
        "menu_count": len(menus),
        "selected_item_count": sum(len(menu["items"]) for menu in menus),
        "priced_item_count": sum(
            1
            for menu in menus
            for item in menu["items"]
            if any(
                variant.get("price") is not None or variant.get("price_min") is not None
                for variant in item["variants"]
            )
        ),
        "results": [{key: value for key, value in result.items() if key != "menu"} for result in results],
    }
    _write_json(RUN_SUMMARY_PATH, summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run resumable Faculty AI visual-full OCR for collected menus.")
    parser.add_argument("--restaurant-id", action="append", dest="restaurant_ids")
    parser.add_argument("--max-items", type=int, default=10)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if not 5 <= args.max_items <= 20:
        parser.error("--max-items must be between 5 and 20")
    summary = run_batch(
        restaurant_ids=set(args.restaurant_ids or []) or None,
        maximum_items=args.max_items,
        force=args.force,
    )
    print(json.dumps({key: value for key, value in summary.items() if key != "results"}, ensure_ascii=False, indent=2))
    raise SystemExit(1 if summary["failed_count"] else 0)


if __name__ == "__main__":
    main()
