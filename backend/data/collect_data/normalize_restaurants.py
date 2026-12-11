from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
SHORTLIST_PATH = BASE_DIR / "shortlist_20.json"
RAW_CANDIDATES_PATH = BASE_DIR / "q1_q5_osm_candidates_raw.json"
PROCESSED_DIR = BASE_DIR / "processed"
OUTPUT_PATH = PROCESSED_DIR / "restaurants.json"
EVIDENCE_PATH = PROCESSED_DIR / "source_evidence.json"
REPORT_PATH = PROCESSED_DIR / "stage_3_normalization_report.md"

DAY_INDEX = {"Mo": 0, "Tu": 1, "We": 2, "Th": 3, "Fr": 4, "Sa": 5, "Su": 6}

CURATED_TAGS: dict[str, list[tuple[str, str, str, float]]] = {
    "node/10288742609": [("cuisine", "vietnamese", "osm_and_name", 0.95), ("dish_category", "bread", "osm_and_name", 0.95), ("occasion", "quick-lunch", "manual_curation", 0.80)],
    "node/11616168569": [("cuisine", "vietnamese", "official_source", 0.90), ("occasion", "group", "manual_curation", 0.75)],
    "node/4369409590": [("cuisine", "vietnamese", "name_and_osm", 0.90), ("dish_category", "rice", "name_and_osm", 0.95), ("occasion", "quick-lunch", "manual_curation", 0.80)],
    "node/6341024086": [("cuisine", "japanese", "osm", 0.85), ("cuisine", "western", "osm", 0.85), ("dish_category", "pizza", "name_and_osm", 0.95), ("occasion", "group", "manual_curation", 0.80)],
    "node/4561370930": [("cuisine", "vietnamese", "name_and_osm", 0.95), ("dish_category", "hotpot", "name", 0.90), ("occasion", "group", "manual_curation", 0.85)],
    "node/12470978272": [("cuisine", "vegetarian", "official_source", 0.90), ("diet", "vegetarian", "name_and_official_source", 0.95), ("occasion", "quiet", "manual_curation", 0.70)],
    "node/10289076109": [("cuisine", "vietnamese", "name_and_osm", 0.95), ("dish_category", "noodle", "name", 0.95), ("dish_category", "soup", "name", 0.90), ("occasion", "quick-lunch", "manual_curation", 0.75)],
    "node/12759088201": [("cuisine", "vietnamese", "osm", 0.95), ("occasion", "group", "manual_curation", 0.80)],
    "node/5001507622": [("cuisine", "japanese", "osm", 0.95), ("dish_category", "noodle", "osm", 0.90), ("occasion", "group", "manual_curation", 0.75)],
    "node/11896756570": [("cuisine", "vegetarian", "name_and_official_source", 0.95), ("diet", "vegetarian", "name_and_official_source", 0.95), ("cuisine", "vietnamese", "osm", 0.85)],
    "way/1524793379": [("cuisine", "chinese", "official_source", 0.95), ("dish_category", "dimsum", "official_source", 0.95), ("occasion", "group", "manual_curation", 0.80)],
    "node/6315687793": [("cuisine", "vegetarian", "official_source", 0.95), ("diet", "vegetarian", "official_source", 0.95), ("cuisine", "vietnamese", "osm", 0.85)],
    "way/1493380354": [("cuisine", "chinese", "official_source", 0.95), ("occasion", "group", "official_source", 0.90)],
    "way/1491399180": [("cuisine", "chinese", "official_source", 0.90), ("cuisine", "vietnamese", "official_source", 0.85), ("dish_category", "rice", "name_and_official_source", 0.95), ("occasion", "quick-lunch", "manual_curation", 0.80)],
    "node/14342230289": [("cuisine", "chinese", "official_source", 0.95), ("dish_category", "dimsum", "official_source", 0.95), ("occasion", "group", "manual_curation", 0.85)],
    "way/1536912862": [("cuisine", "vietnamese", "osm_and_official_source", 0.95), ("dish_category", "noodle", "official_source", 0.95), ("dish_category", "soup", "official_source", 0.90), ("occasion", "quick-lunch", "manual_curation", 0.80)],
    "node/2040064098": [("cuisine", "western", "official_source", 0.95), ("dish_category", "pizza", "osm_and_official_source", 0.95), ("occasion", "group", "manual_curation", 0.80)],
    "node/4332395699": [("cuisine", "western", "official_source", 0.90), ("dish_category", "fast-food", "official_source", 0.95), ("occasion", "quick-lunch", "manual_curation", 0.85)],
    "way/1524793387": [("cuisine", "western", "official_source", 0.90), ("dish_category", "fast-food", "official_source", 0.95), ("occasion", "quick-lunch", "manual_curation", 0.85)],
    "node/4676482492": [("cuisine", "vietnamese", "osm_and_official_source", 0.95), ("dish_category", "seafood", "official_source", 0.85), ("occasion", "group", "manual_curation", 0.85)],
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", value.replace("Ð", "Đ")).strip()
    return cleaned or None


def normalize_phone(value: str | None) -> str | None:
    if not value:
        return None
    first = re.split(r"[;/]", value)[0].strip()
    digits = re.sub(r"\D", "", first)
    if not digits:
        return None
    if digits.startswith("00"):
        return f"+{digits[2:]}"
    if digits.startswith("840"):
        return f"+84{digits[3:]}"
    if digits.startswith("84"):
        return f"+{digits}"
    if digits.startswith("0"):
        return f"+84{digits[1:]}"
    if len(digits) >= 9:
        return f"+{digits}"
    return None


def expand_days(expression: str) -> set[int] | None:
    expression = expression.strip()
    if not expression:
        return set(range(7))
    days: set[int] = set()
    for token in expression.split(","):
        token = token.strip()
        if token in DAY_INDEX:
            days.add(DAY_INDEX[token])
            continue
        match = re.fullmatch(r"(Mo|Tu|We|Th|Fr|Sa|Su)-(Mo|Tu|We|Th|Fr|Sa|Su)", token)
        if not match:
            return None
        start, end = DAY_INDEX[match.group(1)], DAY_INDEX[match.group(2)]
        current = start
        while True:
            days.add(current)
            if current == end:
                break
            current = (current + 1) % 7
    return days


def parse_opening_hours(value: str | None) -> tuple[list[dict[str, Any]], str]:
    hours = {
        day: {
            "weekday": day,
            "open_time": None,
            "close_time": None,
            "crosses_midnight": False,
            "status": "unknown",
        }
        for day in range(7)
    }
    if not value:
        return list(hours.values()), "missing"
    if value.strip() == "24/7":
        for day in range(7):
            hours[day].update(open_time="00:00", close_time="00:00", crosses_midnight=True, status="known")
        return list(hours.values()), "parsed"

    for rule in value.split(";"):
        rule = rule.strip()
        match = re.fullmatch(
            r"(?:(?P<days>(?:Mo|Tu|We|Th|Fr|Sa|Su)(?:-(?:Mo|Tu|We|Th|Fr|Sa|Su))?(?:,(?:Mo|Tu|We|Th|Fr|Sa|Su))*)\s+)?(?P<state>off|\d{2}:\d{2}-\d{2}:\d{2})",
            rule,
        )
        if not match:
            return list(hours.values()), "unparsed"
        days = expand_days(match.group("days") or "")
        if days is None:
            return list(hours.values()), "unparsed"
        state = match.group("state")
        for day in days:
            if state == "off":
                hours[day]["status"] = "closed"
                continue
            open_time, close_time = state.split("-")
            hours[day].update(
                open_time=open_time,
                close_time=close_time,
                crosses_midnight=close_time <= open_time,
                status="known",
            )
    return list(hours.values()), "parsed"


def build_tags(external_id: str) -> list[dict[str, Any]]:
    return [
        {"type": tag_type, "value": value, "source": source, "confidence": confidence}
        for tag_type, value, source, confidence in CURATED_TAGS.get(external_id, [])
    ]


def normalize() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    shortlist = json.loads(SHORTLIST_PATH.read_text(encoding="utf-8"))["restaurants"]
    raw_document = json.loads(RAW_CANDIDATES_PATH.read_text(encoding="utf-8"))
    raw_by_id = {candidate["external_id"]: candidate for candidate in raw_document["candidates"]}
    collected_at = raw_document["metadata"]["collected_at"]

    restaurants: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for selected in shortlist:
        external_id = f"{selected['osm_type']}/{selected['osm_id']}"
        raw = raw_by_id[external_id]
        hours, hours_status = parse_opening_hours(raw.get("opening_hours"))
        official_url = selected.get("official_url") or None
        restaurant = {
            "id": selected["restaurant_id"],
            "external_provider": "osm",
            "external_id": external_id,
            "name": clean_text(selected["name"]),
            "address_line": clean_text(selected.get("address_line")),
            "ward": clean_text(selected.get("ward")),
            "district": selected["district"],
            "city": "TP. Hồ Chí Minh",
            "latitude": float(selected["latitude"]),
            "longitude": float(selected["longitude"]),
            "phone": normalize_phone(selected.get("phone")),
            "rating": None,
            "review_count": None,
            "price_level": None,
            "data_status": "partial" if official_url else "unverified",
            "source_name": "OpenStreetMap contributors",
            "source_url": selected["osm_url"],
            "collected_at": collected_at,
            "updated_at": raw.get("source_updated_at"),
            "is_active": 1,
            "hours": hours,
            "tags": build_tags(external_id),
        }
        restaurants.append(restaurant)
        evidence.append(
            {
                "restaurant_id": restaurant["id"],
                "primary_source": selected["osm_url"],
                "secondary_source": official_url,
                "secondary_source_status": "candidate_needs_user_review",
                "opening_hours_raw": raw.get("opening_hours"),
                "opening_hours_parse_status": hours_status,
                "tag_sources": sorted({tag["source"] for tag in restaurant["tags"]}),
                "review_status": selected["review_status"],
            }
        )
    return restaurants, evidence


def write_report(restaurants: list[dict[str, Any]], evidence: list[dict[str, Any]]) -> None:
    known_hours = sum(any(hour["status"] == "known" for hour in item["hours"]) for item in restaurants)
    with_phone = sum(bool(item["phone"]) for item in restaurants)
    with_ward = sum(bool(item["ward"]) for item in restaurants)
    tag_count = sum(len(item["tags"]) for item in restaurants)
    unparsed = [item["restaurant_id"] for item in evidence if item["opening_hours_parse_status"] == "unparsed"]
    lines = [
        "# Báo cáo Giai đoạn 3: Chuẩn hóa restaurant, hours và tags",
        "",
        f"- Generated at: `{utc_now()}`",
        f"- Restaurants: **{len(restaurants)}**",
        f"- Quận 1: **{sum(item['district'] == 'Quận 1' for item in restaurants)}**",
        f"- Quận 5: **{sum(item['district'] == 'Quận 5' for item in restaurants)}**",
        f"- Có giờ mở cửa parse được: **{known_hours}/{len(restaurants)}**",
        f"- Có phone chuẩn hóa: **{with_phone}/{len(restaurants)}**",
        f"- Có ward từ nguồn: **{with_ward}/{len(restaurants)}**",
        f"- Tổng tags: **{tag_count}**",
        "- Rating, review count và price level: **giữ null**, không suy đoán.",
        "",
        "## Quy tắc",
        "",
        "- Mỗi quán có đúng 7 trạng thái giờ theo weekday 0–6; ngày thiếu giữ `unknown`.",
        "- Chuỗi giờ chỉ được parse khi khớp chắc chắn với cú pháp đang hỗ trợ.",
        "- Tag chỉ dùng các giá trị phục vụ use case tìm món/recommendation và luôn có source/confidence.",
        "- Website thứ hai được giữ trong `source_evidence.json` vì schema restaurant chỉ có một `source_url`.",
        "- Chưa có bản ghi `verified`; việc xác minh cuối cùng vẫn cần Nghiệp review.",
        "",
        "## Giờ chưa parse được",
        "",
        *(f"- `{restaurant_id}`" for restaurant_id in unparsed),
    ]
    if not unparsed:
        lines.append("- Không có.")
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    restaurants, evidence = normalize()
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(restaurants, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    EVIDENCE_PATH.write_text(
        json.dumps(
            {
                "metadata": {
                    "generated_at": utc_now(),
                    "status": "needs_user_review",
                    "attribution": "© OpenStreetMap contributors",
                    "license": "ODbL 1.0",
                },
                "sources": evidence,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    write_report(restaurants, evidence)
    print(f"Normalized {len(restaurants)} restaurants")
    print(f"Output: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()

