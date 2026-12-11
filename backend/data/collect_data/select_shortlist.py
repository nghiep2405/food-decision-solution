from __future__ import annotations

import csv
import json
import math
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
INPUT_PATH = BASE_DIR / "q1_q5_osm_candidates_raw.json"
SHORTLIST_PATH = BASE_DIR / "shortlist_20.json"
MANIFEST_PATH = BASE_DIR / "restaurant_collection_manifest.csv"
REPORT_PATH = BASE_DIR / "stage_1_2_report.md"

DISTRICTS = ("Quận 1", "Quận 5")
TARGET_PER_DISTRICT = 10

# Curated after inspecting the OSM candidates. The list intentionally favors
# identifiable restaurants with useful dish/menu diversity over pure score order.
CURATED_EXTERNAL_IDS = {
    "Quận 1": (
        "node/10288742609",  # Bánh Mì Huynh Hoa
        "node/11616168569",  # Bếp Mẹ Ỉn
        "node/4369409590",   # Cơm Gà Tam Kỳ Hồng Nga
        "node/6341024086",   # Pizza 4P's - Thủ Khoa Huân
        "node/4561370930",   # Lẩu Mắm Bà Dú
        "node/12470978272",  # O Plant Based
        "node/10289076109",  # Phở Việt Nam
        "node/12759088201",  # Quán Bụi - Lê Thánh Tôn
        "node/5001507622",   # Phố Nhật Quán
        "node/11896756570",  # Shanti Veggie
    ),
    "Quận 5": (
        "way/1524793379",    # Baoz Dimsum
        "node/6315687793",   # Buddha Chay
        "way/1493380354",    # Nhà Hàng Ái Huê
        "way/1491399180",    # Cơm gà Đông Nguyên
        "node/14342230289",  # Dim Tu Tac
        "way/1536912862",    # Phở Lệ
        "node/2040064098",   # Pizza Hut Nguyễn Trãi
        "node/4332395699",   # Jollibee Trần Hưng Đạo
        "way/1524793387",    # Lotteria Nguyễn Tri Phương
        "node/4676482492",   # Nhà Hàng Út Cà Mau
    ),
}

OFFICIAL_SOURCE_OVERRIDES = {
    "way/1524793379": "https://baozdimsum.com/",
    "node/6315687793": "https://buddhachay.vn/lien-he",
    "way/1493380354": "https://nhahangaihue.com/",
    "way/1491399180": "https://comgadongnguyen.vn/pages/thuc-don",
    "node/14342230289": "https://dimtutac.com/",
    "way/1536912862": "https://phole.vn/about",
    "node/2040064098": "https://pizzahut.vn/",
    "node/4332395699": "https://jollibee.com.vn/",
    "way/1524793387": "https://www.lotteria.vn/cua-hang-ap-dung-coupon-thanh-vien-moi",
}

DISPLAY_NAME_OVERRIDES = {
    "node/6341024086": "Pizza 4P's - Thủ Khoa Huân",
    "node/4332395699": "Jollibee Trần Hưng Đạo",
    "way/1493380354": "Nhà Hàng Ái Huê",
    "way/1524793387": "Lotteria Nguyễn Tri Phương",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def ascii_slug(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.replace("đ", "d").replace("Đ", "D"))
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", ascii_text)).strip("-")


def normalized_name(value: str) -> str:
    return ascii_slug(value).replace("-", " ")


def haversine_km(first: dict[str, Any], second: dict[str, Any]) -> float:
    radius = 6371.0088
    lat1 = math.radians(first["latitude"])
    lat2 = math.radians(second["latitude"])
    dlat = lat2 - lat1
    dlon = math.radians(second["longitude"] - first["longitude"])
    value = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(value))


def completeness_score(candidate: dict[str, Any]) -> tuple[int, list[str]]:
    score = 1
    reasons = ["có tên và tọa độ OSM"]
    weighted_fields = (
        ("address_line", 3, "có địa chỉ đường"),
        ("ward", 1, "có phường/khu vực"),
        ("cuisine", 2, "có cuisine"),
        ("opening_hours", 2, "có giờ mở cửa"),
        ("phone", 2, "có số liên hệ"),
        ("official_url", 4, "có URL kiểm tra bổ sung"),
    )
    for field, weight, reason in weighted_fields:
        if candidate.get(field):
            score += weight
            reasons.append(reason)
    if candidate.get("amenity") == "restaurant":
        score += 1
    if (candidate.get("source_updated_at") or "") >= "2025-01-01":
        score += 1
        reasons.append("OSM được cập nhật từ 2025")
    return score, reasons


def is_near_duplicate(candidate: dict[str, Any], selected: list[dict[str, Any]]) -> bool:
    name = normalized_name(candidate["name"])
    for item in selected:
        other_name = normalized_name(item["name"])
        if name == other_name:
            return True
        if haversine_km(candidate, item) < 0.04 and (name in other_name or other_name in name):
            return True
    return False


def select_for_district(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ranked: list[dict[str, Any]] = []
    for candidate in candidates:
        candidate = dict(candidate)
        if candidate["external_id"] in DISPLAY_NAME_OVERRIDES:
            candidate["name"] = DISPLAY_NAME_OVERRIDES[candidate["external_id"]]
        if candidate["external_id"] in OFFICIAL_SOURCE_OVERRIDES:
            candidate["official_url"] = OFFICIAL_SOURCE_OVERRIDES[candidate["external_id"]]
        score, reasons = completeness_score(candidate)
        ranked.append({**candidate, "completeness_score": score, "selection_reasons": reasons})
    ranked.sort(
        key=lambda item: (
            -item["completeness_score"],
            0 if item.get("official_url") else 1,
            0 if item.get("address_line") else 1,
            item["name"].casefold(),
        )
    )

    district = candidates[0]["district"] if candidates else ""
    curated_ids = CURATED_EXTERNAL_IDS.get(district, ())
    by_id = {candidate["external_id"]: candidate for candidate in ranked}
    missing = [external_id for external_id in curated_ids if external_id not in by_id]
    if missing:
        raise RuntimeError(f"Curated shortlist {district} thiếu OSM IDs: {missing}")
    if curated_ids:
        return [by_id[external_id] for external_id in curated_ids]

    selected: list[dict[str, Any]] = []
    cuisine_counts: dict[str, int] = {}
    for minimum_distance in (0.35, 0.2, 0.08, 0.0):
        for candidate in ranked:
            if len(selected) >= TARGET_PER_DISTRICT:
                return selected
            if any(candidate["external_id"] == item["external_id"] for item in selected):
                continue
            if is_near_duplicate(candidate, selected):
                continue
            cuisine_key = (candidate.get("cuisine") or "unknown").split(";")[0].strip().lower()
            if cuisine_counts.get(cuisine_key, 0) >= 3 and minimum_distance > 0:
                continue
            if selected and minimum_distance > 0:
                if min(haversine_km(candidate, item) for item in selected) < minimum_distance:
                    continue
            selected.append(candidate)
            cuisine_counts[cuisine_key] = cuisine_counts.get(cuisine_key, 0) + 1
    return selected


def manifest_row(candidate: dict[str, Any], index: int) -> dict[str, Any]:
    district_suffix = "q1" if candidate["district"] == "Quận 1" else "q5"
    restaurant_id = f"{ascii_slug(candidate['name'])}-{district_suffix}"
    source_count = 1 + int(bool(candidate.get("official_url")))
    notes = [
        "Shortlist tự động từ OSM; cần người dùng xác nhận quán còn hoạt động và đúng chi nhánh.",
        "Cần tìm/kiểm tra menu trước Giai đoạn 3.",
    ]
    if not candidate.get("address_line"):
        notes.append("OSM chưa có địa chỉ đường.")
    if not candidate.get("official_url"):
        notes.append("Chưa có URL chính thức thứ hai trong OSM.")
    return {
        "priority": index,
        "restaurant_id": restaurant_id,
        "name": candidate["name"],
        "district": candidate["district"],
        "ward": candidate.get("ward"),
        "address_line": candidate.get("address_line"),
        "latitude": candidate["latitude"],
        "longitude": candidate["longitude"],
        "osm_type": candidate["osm_type"],
        "osm_id": candidate["osm_id"],
        "osm_url": candidate["osm_url"],
        "official_url": candidate.get("official_url"),
        "phone": candidate.get("phone"),
        "opening_hours_source": candidate.get("opening_hours"),
        "cuisine": candidate.get("cuisine"),
        "amenity": candidate.get("amenity"),
        "source_count": source_count,
        "completeness_score": candidate["completeness_score"],
        "selection_reason": "; ".join(candidate["selection_reasons"]),
        "menu_source": "",
        "menu_permission_status": "not_checked",
        "collected_by": "Codex / OpenStreetMap import",
        "collected_at": utc_now(),
        "verified_by": "",
        "verified_at": "",
        "data_status": "partial" if source_count >= 2 else "unverified",
        "review_status": "needs_user_review",
        "notes": " ".join(notes),
    }


def write_manifest(rows: list[dict[str, Any]]) -> None:
    with MANIFEST_PATH.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def write_report(source: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    lines = [
        "# Báo cáo Giai đoạn 1–2: Thu thập và shortlist quán ăn",
        "",
        f"- Thời điểm sinh shortlist: `{utc_now()}`",
        f"- Tổng ứng viên OSM: **{len(source['candidates'])}**",
        f"- Shortlist: **{len(rows)}** quán (10 Quận 1, 10 Quận 5)",
        "- Trạng thái: **chờ Nghiệp review thủ công trước Giai đoạn 3**",
        "- Nguồn: © OpenStreetMap contributors, ODbL 1.0",
        "",
        "## Cách chọn",
        "",
        "Ứng viên được chấm theo độ đầy đủ của địa chỉ, cuisine, giờ mở cửa, điện thoại và URL bổ sung. Từ danh sách đó, shortlist được curate theo khả năng nhận diện quán, sự đa dạng món/menu và phân bố giữa hai quận. Điểm số chỉ dùng để ưu tiên kiểm tra, không phải rating chất lượng quán.",
        "",
        "## Shortlist cần review",
        "",
        "| # | Quận | Quán | Địa chỉ OSM | Cuisine | Điểm dữ liệu | Nguồn |",
        "|---:|---|---|---|---|---:|---|",
    ]
    for row in rows:
        sources = f"[OSM]({row['osm_url']})"
        if row.get("official_url"):
            sources += f" · [URL bổ sung]({row['official_url']})"
        lines.append(
            f"| {row['priority']} | {row['district']} | {row['name']} | "
            f"{row.get('address_line') or 'Chưa có'} | {row.get('cuisine') or 'Chưa có'} | "
            f"{row['completeness_score']} | {sources} |"
        )

    lines.extend(
        [
            "",
            "## Những việc người review cần xác nhận",
            "",
            "1. Quán còn hoạt động và đúng chi nhánh tại tọa độ đã ghi.",
            "2. Tên/địa chỉ OSM có cần sửa chính tả hay bổ sung phường không.",
            "3. URL bổ sung có thật sự thuộc quán/chi nhánh này không.",
            "4. Có nguồn menu hợp lệ và nhóm được phép sử dụng ảnh hay không.",
            "5. Nếu loại một quán, chọn ứng viên thay thế từ `q1_q5_osm_candidates.csv`.",
            "",
            "## Giới hạn",
            "",
            "- Boundary Quận 1 và Quận 5 hiện được OSM/Nominatim đánh dấu `historic`; dự án dùng phạm vi quận lịch sử đúng theo đề bài.",
            "- `official_url` lấy từ tag OSM hoặc kết quả tìm website chính thức; vẫn cần người review mở và kiểm tra đúng chi nhánh.",
            "- Shortlist chưa có menu và chưa được chuyển vào database runtime.",
            "- Bản ghi có URL bổ sung được đặt `partial`, bản ghi chỉ có OSM giữ `unverified`; không có bản ghi nào tự động được đánh dấu `verified`.",
        ]
    )
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    source = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    selected: list[dict[str, Any]] = []
    for district in DISTRICTS:
        district_candidates = [item for item in source["candidates"] if item["district"] == district]
        chosen = select_for_district(district_candidates)
        if len(chosen) != TARGET_PER_DISTRICT:
            raise RuntimeError(
                f"{district} chỉ chọn được {len(chosen)}/{TARGET_PER_DISTRICT} ứng viên."
            )
        selected.extend(chosen)

    rows = [manifest_row(candidate, index) for index, candidate in enumerate(selected, start=1)]
    if len({row["restaurant_id"] for row in rows}) != len(rows):
        raise RuntimeError("Shortlist tạo restaurant_id bị trùng.")
    if any(row["review_status"] != "needs_user_review" for row in rows):
        raise RuntimeError("Shortlist chưa review phải giữ needs_user_review.")

    SHORTLIST_PATH.write_text(
        json.dumps(
            {
                "metadata": {
                    "generated_at": utc_now(),
                    "status": "needs_user_review",
                    "target_per_district": TARGET_PER_DISTRICT,
                    "source_file": INPUT_PATH.name,
                    "selection_method": "completeness score + manual curation for menu/dish diversity",
                },
                "restaurants": rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    write_manifest(rows)
    write_report(source, rows)

    print(f"Shortlisted {len(rows)} restaurants")
    for district in DISTRICTS:
        print(f"{district}: {sum(row['district'] == district for row in rows)}")
    print(f"Review report: {REPORT_PATH}")


if __name__ == "__main__":
    main()

