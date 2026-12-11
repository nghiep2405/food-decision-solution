from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


COLLECT_ROOT = Path(__file__).resolve().parent
RESTAURANTS_PATH = COLLECT_ROOT / "processed" / "restaurants.json"
MENUS_PATH = COLLECT_ROOT / "processed" / "menus" / "normalized_menus.json"
OUTPUT_ROOT = COLLECT_ROOT / "raw" / "reviews"
REVIEWS_PATH = OUTPUT_ROOT / "reviews.json"
MANIFEST_PATH = OUTPUT_ROOT / "review_fixture_manifest.json"
COLLECTED_AT = "2026-12-10T00:00:00Z"
SOURCE_NAME = "synthetic_evaluation_fixture"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _author_hash(restaurant_id: str, index: int) -> str:
    digest = hashlib.sha256(f"review-evaluation|{restaurant_id}|{index}".encode("utf-8")).hexdigest()
    return f"eval-{digest[:20]}"


def _review(
    restaurant_id: str,
    index: int,
    rating: float | None,
    text: str,
    created_at: str,
    author_review_count: int,
    helpful_count: int,
) -> dict[str, Any]:
    return {
        "id": f"review-{restaurant_id}-{index:02d}",
        "restaurant_id": restaurant_id,
        "external_review_id": None,
        "rating": rating,
        "text": text,
        "created_at": created_at,
        "author_hash": _author_hash(restaurant_id, index),
        "author_review_count": author_review_count,
        "helpful_count": helpful_count,
        "language": "vi",
        "source_name": SOURCE_NAME,
        "source_url": None,
        "collected_at": COLLECTED_AT,
        "data_status": "unverified",
    }


def _build_restaurant_reviews(
    restaurant_id: str,
    restaurant_name: str,
    representative_dish: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    duplicate_text = (
        f"{restaurant_name} có món ăn rất ngon, không gian sạch, "
        "phục vụ tốt và nhân viên chu đáo."
    )
    long_neutral_text = (
        f"Tôi ghi nhận trải nghiệm tại {restaurant_name} theo từng bước gồm thời gian đến quán, "
        f"cách sắp xếp bàn, lúc gọi {representative_dish}, thời điểm nhận món, số lượng dụng cụ, "
        "cách trình bày hóa đơn và thời gian rời quán. Phần ghi chép này dài hơn các đánh giá khác "
        "để kiểm tra đặc trưng độ dài văn bản trong bộ đánh giá, nhưng không đưa ra nhận định tốt "
        "hay xấu về nhà hàng. Các chi tiết được mô tả theo thứ tự quan sát và không dùng để kết luận "
        "về chất lượng chung của quán."
    )

    specs = [
        (5, f"{representative_dish} ngon, phần ăn vừa đủ và nhân viên phục vụ chu đáo.", "2026-11-02T11:30:00Z", 18, 4),
        (4, f"Không gian {restaurant_name} sạch, gọi món rõ ràng và thời gian phục vụ hợp lý.", "2026-11-04T18:20:00Z", 7, 2),
        (2, f"Món lên chậm và hơi mặn, trải nghiệm lần này làm mình thất vọng.", "2026-11-06T12:10:00Z", 31, 5),
        (3, f"Mình gọi {representative_dish}; khẩu phần và thời gian chờ đều ở mức trung bình.", "2026-11-08T19:05:00Z", 12, 1),
        (4, "Nhân viên tư vấn tốt, bàn ăn sạch và món được trình bày gọn gàng.", "2026-11-10T10:45:00Z", 44, 7),
        (1, "Đồ ăn dở, phục vụ chậm và khu vực ngồi chưa sạch như mong đợi.", "2026-11-12T20:15:00Z", 9, 3),
        (5, f"Mình hài lòng với {representative_dish}, hương vị ngon và mức giá rõ ràng.", "2026-11-14T13:25:00Z", 22, 6),
        (2, "Thời gian chờ lâu, món hơi nhạt và cách phục vụ còn kém.", "2026-11-16T17:40:00Z", 15, 2),
        (5, duplicate_text, "2026-11-25T12:00:00Z", 1, 0),
        (5, duplicate_text, "2026-11-25T12:03:00Z", 1, 0),
        (5, duplicate_text, "2026-11-25T12:06:00Z", 1, 0),
        (5, "Món rất dở, phục vụ chậm và thái độ nhân viên kém.", "2026-11-20T18:00:00Z", 3, 0),
        (1, "Món rất ngon, nhân viên chu đáo và phục vụ tốt.", "2026-11-21T18:30:00Z", 2, 0),
        (3, long_neutral_text, "2026-09-01T09:00:00Z", 186, 24),
        (1, "Tệ.", "2026-11-18T09:10:00Z", 1, 0),
        (4, f"Quán có hướng dẫn món rõ ràng, {representative_dish} vừa vị và phục vụ tốt.", "2026-11-22T11:55:00Z", 27, 3),
        (2, "Khu vực bàn ăn hơi bẩn, món lên chậm nên mình chưa hài lòng.", "2026-11-23T20:05:00Z", 13, 2),
        (3, "Mình ghé vào buổi tối, số lượng khách vừa phải và chỗ ngồi còn trống.", "2026-11-24T19:45:00Z", 56, 1),
    ]
    reviews = [
        _review(restaurant_id, index, rating, text, created_at, author_count, helpful)
        for index, (rating, text, created_at, author_count, helpful) in enumerate(specs, start=1)
    ]
    expected = {
        "restaurant_id": restaurant_id,
        "review_count": len(reviews),
        "duplicate_group_ids": [reviews[index]["id"] for index in (8, 9, 10)],
        "posting_burst_ids": [reviews[index]["id"] for index in (8, 9, 10)],
        "text_rating_conflict_ids": [reviews[index]["id"] for index in (11, 12)],
        "extreme_rating_ids": [reviews[index]["id"] for index in (8, 9, 10, 14)],
        "metadata_outlier_candidate_id": reviews[13]["id"],
    }
    return reviews, expected


def generate() -> dict[str, Any]:
    restaurants = _read(RESTAURANTS_PATH)
    menus = {menu["restaurant_id"]: menu for menu in _read(MENUS_PATH)}
    all_reviews: list[dict[str, Any]] = []
    expected_scenarios: list[dict[str, Any]] = []

    for restaurant in restaurants:
        restaurant_id = restaurant["id"]
        menu = menus[restaurant_id]
        representative_dish = menu["items"][0]["original_name"]
        reviews, expected = _build_restaurant_reviews(
            restaurant_id,
            restaurant["name"],
            representative_dish,
        )
        all_reviews.extend(reviews)
        expected_scenarios.append(expected)

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    REVIEWS_PATH.write_text(
        json.dumps(all_reviews, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    manifest = {
        "dataset_type": "synthetic_evaluation_fixture",
        "purpose": "Exercise Review Reliability algorithms without presenting the records as real customer reviews.",
        "restaurant_count": len(restaurants),
        "reviews_per_restaurant": 18,
        "review_count": len(all_reviews),
        "source_name": SOURCE_NAME,
        "data_status": "unverified",
        "generated_at": COLLECTED_AT,
        "expected_scenarios": expected_scenarios,
    }
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


if __name__ == "__main__":
    result = generate()
    print(
        json.dumps(
            {key: value for key, value in result.items() if key != "expected_scenarios"},
            ensure_ascii=True,
            indent=2,
        )
    )
