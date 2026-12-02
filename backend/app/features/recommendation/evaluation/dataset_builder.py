"""Deterministic 18-restaurant evaluation fixture and 36 labeled SearchContexts (24 dev / 12 holdout test) for FINAL-05."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import Any

from app.data.seed_db import _seed_menus, _seed_restaurants, _seed_reviews, seed_database


EVAL_DIR = Path(__file__).resolve().parent
BENCHMARK_JSON_PATH = EVAL_DIR / "benchmark_contexts_36.json"

# 8 additional synthetic evaluation restaurants (paired with the 10 base restaurants = 18 total)
# so every dish/cuisine cluster has 3–5 competing candidates with distinct distance, price,
# rating, menu verification, and review reliability trade-offs.
EXTRA_EVAL_RESTAURANTS: list[dict[str, Any]] = [
    {
        "id": "eval-bun-bo-co-lan",
        "external_provider": "synthetic_eval",
        "external_id": "eval-001",
        "name": "Bún Bò Cô Lan",
        "address_line": "18 Nguyễn Thị Minh Khai",
        "ward": None,
        "district": "Quận 1",
        "city": "TP. Hồ Chí Minh",
        "latitude": 10.7845,
        "longitude": 106.7015,
        "phone": None,
        "rating": 4.9,
        "review_count": 310,
        "price_level": 3,
        "data_status": "verified",
        "source_name": "synthetic_eval",
        "source_url": None,
        "collected_at": "2026-11-25T00:00:00Z",
        "updated_at": "2026-11-25T00:00:00Z",
        "is_active": 1,
        "hours": [
            {"weekday": 0, "open_time": "07:00", "close_time": "21:00", "status": "known"},
            {"weekday": 6, "open_time": "07:00", "close_time": "21:00", "status": "known"},
        ],
        "tags": [
            {"type": "cuisine", "value": "vietnamese", "confidence": 1.0},
            {"type": "dish_category", "value": "noodle", "confidence": 1.0},
            {"type": "flavor", "value": "spicy", "confidence": 0.9},
        ],
    },
    {
        "id": "eval-bun-bo-hem-nho",
        "external_provider": "synthetic_eval",
        "external_id": "eval-002",
        "name": "Bún Bò Hẻm Nhỏ",
        "address_line": "55 Điện Biên Phủ",
        "ward": None,
        "district": "Quận 3",
        "city": "TP. Hồ Chí Minh",
        "latitude": 10.7712,
        "longitude": 106.6960,
        "phone": None,
        "rating": 4.2,
        "review_count": 68,
        "price_level": 1,
        "data_status": "verified",
        "source_name": "synthetic_eval",
        "source_url": None,
        "collected_at": "2026-11-25T00:00:00Z",
        "updated_at": "2026-11-25T00:00:00Z",
        "is_active": 1,
        "hours": [
            {"weekday": 0, "open_time": "06:30", "close_time": "14:00", "status": "known"},
            {"weekday": 6, "open_time": "06:30", "close_time": "14:00", "status": "known"},
        ],
        "tags": [
            {"type": "cuisine", "value": "vietnamese", "confidence": 1.0},
            {"type": "dish_category", "value": "noodle", "confidence": 1.0},
            {"type": "occasion", "value": "quick-lunch", "confidence": 0.9},
        ],
    },
    {
        "id": "eval-com-tam-dem-sg",
        "external_provider": "synthetic_eval",
        "external_id": "eval-003",
        "name": "Cơm Tấm Đêm Sài Gòn",
        "address_line": "140 Võ Văn Tần",
        "ward": None,
        "district": "Quận 3",
        "city": "TP. Hồ Chí Minh",
        "latitude": 10.7748,
        "longitude": 106.6890,
        "phone": None,
        "rating": 4.7,
        "review_count": 410,
        "price_level": 2,
        "data_status": "verified",
        "source_name": "synthetic_eval",
        "source_url": None,
        "collected_at": "2026-11-25T00:00:00Z",
        "updated_at": "2026-11-25T00:00:00Z",
        "is_active": 1,
        "hours": [
            {"weekday": 0, "open_time": "17:00", "close_time": "23:30", "status": "known"},
            {"weekday": 6, "open_time": "17:00", "close_time": "23:30", "status": "known"},
        ],
        "tags": [
            {"type": "cuisine", "value": "vietnamese", "confidence": 1.0},
            {"type": "dish_category", "value": "rice", "confidence": 1.0},
        ],
    },
    {
        "id": "eval-pho-gia-truyen-q1",
        "external_provider": "synthetic_eval",
        "external_id": "eval-004",
        "name": "Phở Gia Truyền Quận 1",
        "address_line": "29 Lý Tự Trọng",
        "ward": None,
        "district": "Quận 1",
        "city": "TP. Hồ Chí Minh",
        "latitude": 10.7705,
        "longitude": 106.6998,
        "phone": None,
        "rating": 4.6,
        "review_count": 290,
        "price_level": 2,
        "data_status": "verified",
        "source_name": "synthetic_eval",
        "source_url": None,
        "collected_at": "2026-11-25T00:00:00Z",
        "updated_at": "2026-11-25T00:00:00Z",
        "is_active": 1,
        "hours": [
            {"weekday": 0, "open_time": "06:00", "close_time": "22:00", "status": "known"},
            {"weekday": 6, "open_time": "06:00", "close_time": "22:00", "status": "known"},
        ],
        "tags": [
            {"type": "cuisine", "value": "vietnamese", "confidence": 1.0},
            {"type": "dish_category", "value": "noodle", "confidence": 1.0},
            {"type": "occasion", "value": "breakfast", "confidence": 0.9},
        ],
    },
    {
        "id": "eval-chay-tinh-tam",
        "external_provider": "synthetic_eval",
        "external_id": "eval-005",
        "name": "Nhà Hàng Chay Tịnh Tâm",
        "address_line": "62 Pasteur",
        "ward": None,
        "district": "Quận 1",
        "city": "TP. Hồ Chí Minh",
        "latitude": 10.7730,
        "longitude": 106.7008,
        "phone": None,
        "rating": 4.6,
        "review_count": 215,
        "price_level": 2,
        "data_status": "verified",
        "source_name": "synthetic_eval",
        "source_url": None,
        "collected_at": "2026-11-25T00:00:00Z",
        "updated_at": "2026-11-25T00:00:00Z",
        "is_active": 1,
        "hours": [
            {"weekday": 0, "open_time": "09:00", "close_time": "21:30", "status": "known"},
            {"weekday": 6, "open_time": "09:00", "close_time": "21:30", "status": "known"},
        ],
        "tags": [
            {"type": "cuisine", "value": "vegetarian", "confidence": 1.0},
            {"type": "diet", "value": "vegan-friendly", "confidence": 1.0},
            {"type": "occasion", "value": "quiet", "confidence": 0.95},
        ],
    },
    {
        "id": "eval-lau-nuong-hoi-ngo",
        "external_provider": "synthetic_eval",
        "external_id": "eval-006",
        "name": "Lẩu & Nướng Hội Ngộ",
        "address_line": "88 Nguyễn Gia Trí",
        "ward": None,
        "district": "Bình Thạnh",
        "city": "TP. Hồ Chí Minh",
        "latitude": 10.8005,
        "longitude": 106.7155,
        "phone": None,
        "rating": 4.6,
        "review_count": 340,
        "price_level": 3,
        "data_status": "verified",
        "source_name": "synthetic_eval",
        "source_url": None,
        "collected_at": "2026-11-25T00:00:00Z",
        "updated_at": "2026-11-25T00:00:00Z",
        "is_active": 1,
        "hours": [
            {"weekday": 0, "open_time": "11:00", "close_time": "23:00", "status": "known"},
            {"weekday": 6, "open_time": "11:00", "close_time": "23:30", "status": "known"},
        ],
        "tags": [
            {"type": "cuisine", "value": "seafood", "confidence": 0.9},
            {"type": "occasion", "value": "group", "confidence": 1.0},
            {"type": "flavor", "value": "spicy", "confidence": 0.8},
        ],
    },
    {
        "id": "eval-goi-cuon-thanh-xuan",
        "external_provider": "synthetic_eval",
        "external_id": "eval-007",
        "name": "Gỏi Cuốn Thanh Xuân",
        "address_line": "24 Trương Định",
        "ward": None,
        "district": "Quận 3",
        "city": "TP. Hồ Chí Minh",
        "latitude": 10.7760,
        "longitude": 106.6915,
        "phone": None,
        "rating": 4.5,
        "review_count": 150,
        "price_level": 1,
        "data_status": "verified",
        "source_name": "synthetic_eval",
        "source_url": None,
        "collected_at": "2026-11-25T00:00:00Z",
        "updated_at": "2026-11-25T00:00:00Z",
        "is_active": 1,
        "hours": [
            {"weekday": 0, "open_time": "10:00", "close_time": "20:00", "status": "known"},
            {"weekday": 6, "open_time": "10:00", "close_time": "20:00", "status": "known"},
        ],
        "tags": [
            {"type": "cuisine", "value": "vietnamese", "confidence": 1.0},
            {"type": "occasion", "value": "quick-lunch", "confidence": 0.9},
        ],
    },
    {
        "id": "eval-mi-quang-hoi-pho",
        "external_provider": "synthetic_eval",
        "external_id": "eval-008",
        "name": "Mì Quảng Hội Phố",
        "address_line": "19 Nguyễn Trãi",
        "ward": None,
        "district": "Quận 5",
        "city": "TP. Hồ Chí Minh",
        "latitude": 10.7592,
        "longitude": 106.6812,
        "phone": None,
        "rating": 4.6,
        "review_count": 190,
        "price_level": 2,
        "data_status": "verified",
        "source_name": "synthetic_eval",
        "source_url": None,
        "collected_at": "2026-11-25T00:00:00Z",
        "updated_at": "2026-11-25T00:00:00Z",
        "is_active": 1,
        "hours": [
            {"weekday": 0, "open_time": "07:00", "close_time": "21:00", "status": "known"},
            {"weekday": 6, "open_time": "07:00", "close_time": "21:00", "status": "known"},
        ],
        "tags": [
            {"type": "cuisine", "value": "central-vietnam", "confidence": 1.0},
            {"type": "dish_category", "value": "noodle", "confidence": 1.0},
        ],
    },
]

EXTRA_EVAL_MENUS: list[dict[str, Any]] = [
    {
        "id": "menu-eval-bun-bo-co-lan",
        "restaurant_id": "eval-bun-bo-co-lan",
        "source_type": "synthetic_fixture",
        "verification_status": "verified",
        "confidence": 0.98,
        "effective_at": "2026-11-25T00:00:00Z",
        "created_at": "2026-11-25T00:00:00Z",
        "is_active": True,
        "notes": "High-rating bún bò but higher price and suspicious duplicate reviews.",
        "items": [
            {
                "id": "co-lan-bun-bo-dac-biet",
                "category": "Món chính",
                "original_name": "Bún bò Huế đặc biệt",
                "normalized_name": "bun bo hue dac biet",
                "description": None,
                "availability": "available",
                "confidence": 0.98,
                "verification_status": "verified",
                "variants": [
                    {"id": "co-lan-v1", "name": "Tô lớn", "price": 95000, "price_min": None, "price_max": None, "confidence": 0.98, "verification_status": "verified"}
                ],
            }
        ],
    },
    {
        "id": "menu-eval-bun-bo-hem-nho",
        "restaurant_id": "eval-bun-bo-hem-nho",
        "source_type": "synthetic_fixture",
        "verification_status": "verified",
        "confidence": 0.95,
        "effective_at": "2026-11-25T00:00:00Z",
        "created_at": "2026-11-25T00:00:00Z",
        "is_active": True,
        "notes": "Budget-friendly nearby bún bò.",
        "items": [
            {
                "id": "hem-nho-bun-bo",
                "category": "Món chính",
                "original_name": "Bún bò Huế",
                "normalized_name": "bun bo hue",
                "description": None,
                "availability": "available",
                "confidence": 0.95,
                "verification_status": "verified",
                "variants": [
                    {"id": "hem-nho-v1", "name": "Tô thường", "price": 50000, "price_min": None, "price_max": None, "confidence": 0.95, "verification_status": "verified"}
                ],
            }
        ],
    },
    {
        "id": "menu-eval-com-tam-dem",
        "restaurant_id": "eval-com-tam-dem-sg",
        "source_type": "synthetic_fixture",
        "verification_status": "verified",
        "confidence": 0.96,
        "effective_at": "2026-11-25T00:00:00Z",
        "created_at": "2026-11-25T00:00:00Z",
        "is_active": True,
        "notes": "Dinner/late-night cơm tấm.",
        "items": [
            {
                "id": "com-tam-dem-suon",
                "category": "Món chính",
                "original_name": "Cơm tấm sườn nướng",
                "normalized_name": "com tam suon nuong",
                "description": None,
                "availability": "available",
                "confidence": 0.96,
                "verification_status": "verified",
                "variants": [
                    {"id": "com-tam-dem-v1", "name": "Một dĩa", "price": 75000, "price_min": None, "price_max": None, "confidence": 0.96, "verification_status": "verified"}
                ],
            }
        ],
    },
    {
        "id": "menu-eval-pho-gia-truyen",
        "restaurant_id": "eval-pho-gia-truyen-q1",
        "source_type": "synthetic_fixture",
        "verification_status": "verified",
        "confidence": 0.97,
        "effective_at": "2026-11-25T00:00:00Z",
        "created_at": "2026-11-25T00:00:00Z",
        "is_active": True,
        "notes": "All-day verified phở in District 1.",
        "items": [
            {
                "id": "pho-gt-tai-nam",
                "category": "Món chính",
                "original_name": "Phở tái nạm",
                "normalized_name": "pho tai nam",
                "description": None,
                "availability": "available",
                "confidence": 0.97,
                "verification_status": "verified",
                "variants": [
                    {"id": "pho-gt-v1", "name": "Tô tiêu chuẩn", "price": 70000, "price_min": None, "price_max": None, "confidence": 0.97, "verification_status": "verified"}
                ],
            }
        ],
    },
    {
        "id": "menu-eval-chay-tinh-tam",
        "restaurant_id": "eval-chay-tinh-tam",
        "source_type": "synthetic_fixture",
        "verification_status": "verified",
        "confidence": 0.98,
        "effective_at": "2026-11-25T00:00:00Z",
        "created_at": "2026-11-25T00:00:00Z",
        "is_active": True,
        "notes": "Reliable verified vegetarian menu (contrasts with la-xanh-bistro conflicted reviews).",
        "items": [
            {
                "id": "tinh-tam-com-chay",
                "category": "Món chính",
                "original_name": "Cơm chay hạt sen",
                "normalized_name": "com chay hat sen",
                "description": None,
                "availability": "available",
                "confidence": 0.98,
                "verification_status": "verified",
                "variants": [
                    {"id": "tinh-tam-v1", "name": "Phần tiêu chuẩn", "price": 78000, "price_min": None, "price_max": None, "confidence": 0.98, "verification_status": "verified"}
                ],
            },
            {
                "id": "tinh-tam-bun-chay",
                "category": "Món nước",
                "original_name": "Bún Huế chay",
                "normalized_name": "bun hue chay",
                "description": None,
                "availability": "available",
                "confidence": 0.98,
                "verification_status": "verified",
                "variants": [
                    {"id": "tinh-tam-v2", "name": "Tô vừa", "price": 72000, "price_min": None, "price_max": None, "confidence": 0.98, "verification_status": "verified"}
                ],
            },
        ],
    },
    {
        "id": "menu-eval-lau-hoi-ngo",
        "restaurant_id": "eval-lau-nuong-hoi-ngo",
        "source_type": "synthetic_fixture",
        "verification_status": "verified",
        "confidence": 0.96,
        "effective_at": "2026-11-25T00:00:00Z",
        "created_at": "2026-11-25T00:00:00Z",
        "is_active": True,
        "notes": "Verified group hotpot & seafood.",
        "items": [
            {
                "id": "hoi-ngo-lau-hai-san",
                "category": "Lẩu",
                "original_name": "Lẩu hải sản",
                "normalized_name": "lau hai san",
                "description": None,
                "availability": "available",
                "confidence": 0.96,
                "verification_status": "verified",
                "variants": [
                    {"id": "hoi-ngo-v1", "name": "Suất bình quân/người", "price": 135000, "price_min": None, "price_max": None, "confidence": 0.96, "verification_status": "verified"}
                ],
            }
        ],
    },
    {
        "id": "menu-eval-goi-cuon",
        "restaurant_id": "eval-goi-cuon-thanh-xuan",
        "source_type": "synthetic_fixture",
        "verification_status": "verified",
        "confidence": 0.97,
        "effective_at": "2026-11-25T00:00:00Z",
        "created_at": "2026-11-25T00:00:00Z",
        "is_active": True,
        "notes": "Light snack & quick lunch.",
        "items": [
            {
                "id": "tx-goi-cuon",
                "category": "Ăn nhẹ",
                "original_name": "Gỏi cuốn tôm thịt",
                "normalized_name": "goi cuon tom thit",
                "description": None,
                "availability": "available",
                "confidence": 0.97,
                "verification_status": "verified",
                "variants": [
                    {"id": "tx-v1", "name": "Phần 4 cuốn", "price": 48000, "price_min": None, "price_max": None, "confidence": 0.97, "verification_status": "verified"}
                ],
            }
        ],
    },
    {
        "id": "menu-eval-mi-quang-hoi-pho",
        "restaurant_id": "eval-mi-quang-hoi-pho",
        "source_type": "synthetic_fixture",
        "verification_status": "verified",
        "confidence": 0.97,
        "effective_at": "2026-11-25T00:00:00Z",
        "created_at": "2026-11-25T00:00:00Z",
        "is_active": True,
        "notes": "Verified Mì Quảng in District 5 (contrasts with unverified mi-quang-song-thu).",
        "items": [
            {
                "id": "hp-mi-quang-ga",
                "category": "Món chính",
                "original_name": "Mì Quảng gà trứng",
                "normalized_name": "mi quang ga trung",
                "description": None,
                "availability": "available",
                "confidence": 0.97,
                "verification_status": "verified",
                "variants": [
                    {"id": "hp-v1", "name": "Tô đầy đủ", "price": 65000, "price_min": None, "price_max": None, "confidence": 0.97, "verification_status": "verified"}
                ],
            }
        ],
    },
]

EXTRA_EVAL_REVIEWS: list[dict[str, Any]] = [
    # Suspicious burst reviews on eval-bun-bo-co-lan (high 4.9 rating but duplicate spam)
    *[
        {
            "id": f"rev-co-lan-{i}",
            "restaurant_id": "eval-bun-bo-co-lan",
            "external_review_id": None,
            "rating": 5.0,
            "text": "Quán xuất sắc tuyệt vời nhất Sài Gòn, nhất định phải thử!",
            "created_at": f"2026-11-20T09:0{i}:00Z",
            "author_hash": f"burst-colan-{i}",
            "author_review_count": 1,
            "helpful_count": 0,
            "language": "vi",
            "source_name": "synthetic_eval",
            "source_url": None,
            "collected_at": "2026-11-25T00:00:00Z",
            "data_status": "unverified",
        }
        for i in range(1, 5)
    ],
    # Diverse clean reviews for reliable restaurants
    *[
        {
            "id": f"rev-clean-{rid}-{i}",
            "restaurant_id": rid,
            "external_review_id": None,
            "rating": float(rating),
            "text": text,
            "created_at": f"2026-11-1{i}T12:00:00Z",
            "author_hash": f"clean-{rid}-{i}",
            "author_review_count": 10 + i * 3,
            "helpful_count": i,
            "language": "vi",
            "source_name": "synthetic_eval",
            "source_url": None,
            "collected_at": "2026-11-25T00:00:00Z",
            "data_status": "verified",
        }
        for rid in (
            "com-tam-pho",
            "pho-sang-mai",
            "eval-bun-bo-hem-nho",
            "eval-com-tam-dem-sg",
            "eval-pho-gia-truyen-q1",
            "eval-chay-tinh-tam",
            "eval-lau-nuong-hoi-ngo",
            "eval-goi-cuon-thanh-xuan",
            "eval-mi-quang-hoi-pho",
        )
        for i, (rating, text) in enumerate(
            [
                (5, f"Món ăn tại {rid} nêm vừa miệng, nguyên liệu tươi và giá niêm yết rõ ràng."),
                (4, f"Không gian {rid} gọn gàng, giờ cao điểm hơi đông nhưng phục vụ nhiệt tình."),
                (5, f"Khẩu phần của {rid} đầy đặn đúng với thực đơn, mình sẽ quay lại."),
            ],
            start=1,
        )
    ],
]


def seed_evaluation_database(connection: sqlite3.Connection) -> None:
    """Seed base 10 restaurants + 8 evaluation restaurants into an isolated SQLite connection."""

    seed_database(connection)
    with connection:
        _seed_restaurants(connection, EXTRA_EVAL_RESTAURANTS)
        _seed_menus(connection, EXTRA_EVAL_MENUS)
        _seed_reviews(connection, EXTRA_EVAL_REVIEWS)


def build_benchmark_36_contexts() -> list[dict[str, Any]]:
    """Generate 36 labeled SearchContexts (18 direct + 18 recommendation; 24 dev + 12 holdout test)."""

    q1 = {"lat": 10.7698, "lng": 106.6995}
    q3 = {"lat": 10.7755, "lng": 106.6900}
    q5 = {"lat": 10.7588, "lng": 106.6808}
    bt = {"lat": 10.8015, "lng": 106.7150}

    def _ctx(
        *,
        mode: str,
        query: str | None,
        center: dict[str, float],
        radius_km: float = 6.0,
        per_person: int | None = 100000,
        diner_count: int = 2,
        cuisines: list[str] | None = None,
        flavors: list[str] | None = None,
        occasion: str | None = None,
        is_cold_start: bool = False,
        time: str | None = "lunch",
        min_rating: float | None = 4.0,
        open_now: bool = False,
    ) -> dict[str, Any]:
        has_prefs = bool(cuisines or flavors)
        return {
            "mode": mode,
            "query": query,
            "preferences": {
                "cuisines": cuisines or [],
                "flavors": flavors or [],
                "occasion": occasion,
                "historyItems": None,
                "isColdStart": is_cold_start,
            },
            "searchCenter": center,
            "searchArea": {"mode": "circle", "radiusKm": radius_km, "bounds": None},
            "budget": (
                {
                    "mode": "perPerson",
                    "amount": per_person,
                    "perPersonBudget": per_person,
                    "totalBudget": per_person * diner_count,
                }
                if per_person is not None
                else None
            ),
            "dinerCount": diner_count,
            "time": time,
            "filters": {"minRating": min_rating, "openNow": open_now, "sortBy": "recommended"},
            "consent": {
                "locationGps": False,
                "preferences": has_prefs,
                "eatingHistory": False,
            },
            "candidateSource": "local",
        }

    contexts: list[dict[str, Any]] = [
        # ================= DIRECT SEARCH: 12 DEV + 6 TEST =================
        {
            "id": "DIR-DEV-01",
            "split": "dev",
            "mode": "direct",
            "label": "Bún bò Huế quanh Q1 ngân sách 85k (ưu tiên verified & review sạch)",
            "searchContext": _ctx(mode="direct", query="bún bò Huế", center=q1, radius_km=5.0, per_person=85000),
            "relevance": {"quan-goc-hue": 3, "eval-bun-bo-hem-nho": 2, "bun-bo-ba-nam": 1, "eval-bun-bo-co-lan": 0},
        },
        {
            "id": "DIR-DEV-02",
            "split": "dev",
            "mode": "direct",
            "label": "Bún bò tiết kiệm dưới 60k gần Q3",
            "searchContext": _ctx(mode="direct", query="bún bò", center=q3, radius_km=5.0, per_person=60000),
            "relevance": {"eval-bun-bo-hem-nho": 3, "bun-bo-ba-nam": 1},
        },
        {
            "id": "DIR-DEV-03",
            "split": "dev",
            "mode": "direct",
            "label": "Bún bò ngân sách rộng 120k nhưng cần tránh quán spam review",
            "searchContext": _ctx(mode="direct", query="bún bò", center=q1, radius_km=6.0, per_person=120000),
            "relevance": {"quan-goc-hue": 3, "eval-bun-bo-hem-nho": 2, "eval-bun-bo-co-lan": 2, "bun-bo-ba-nam": 1},
        },
        {
            "id": "DIR-DEV-04",
            "split": "dev",
            "mode": "direct",
            "label": "Cơm tấm ăn trưa đang mở cửa ở Q3 (12:00)",
            "searchContext": _ctx(mode="direct", query="cơm tấm", center=q3, radius_km=4.0, per_person=80000, time="12:00", open_now=True),
            "relevance": {"com-tam-pho": 3, "eval-com-tam-dem-sg": 0},
        },
        {
            "id": "DIR-DEV-05",
            "split": "dev",
            "mode": "direct",
            "label": "Cơm tấm ăn tối/khuya đang mở cửa ở Q3 (21:30)",
            "searchContext": _ctx(mode="direct", query="cơm tấm", center=q3, radius_km=4.0, per_person=90000, time="21:30", open_now=True),
            "relevance": {"eval-com-tam-dem-sg": 3, "com-tam-pho": 0},
        },
        {
            "id": "DIR-DEV-06",
            "split": "dev",
            "mode": "direct",
            "label": "Phở buổi sáng quanh Q1 dưới 80k",
            "searchContext": _ctx(mode="direct", query="phở", center=q1, radius_km=5.0, per_person=80000, time="08:00", open_now=True),
            "relevance": {"eval-pho-gia-truyen-q1": 3, "pho-sang-mai": 2},
        },
        {
            "id": "DIR-DEV-07",
            "split": "dev",
            "mode": "direct",
            "label": "Phở buổi sáng ngay tâm Q5 tiết kiệm",
            "searchContext": _ctx(mode="direct", query="phở", center=q5, radius_km=4.0, per_person=75000, time="08:00", open_now=True),
            "relevance": {"pho-sang-mai": 3, "eval-pho-gia-truyen-q1": 2},
        },
        {
            "id": "DIR-DEV-08",
            "split": "dev",
            "mode": "direct",
            "label": "Mì Quảng ở Q5 (so sánh quán verified đủ giá vs unverified thiếu giá)",
            "searchContext": _ctx(mode="direct", query="mì Quảng", center=q5, radius_km=4.0, per_person=80000),
            "relevance": {"eval-mi-quang-hoi-pho": 3, "mi-quang-song-thu": 1},
        },
        {
            "id": "DIR-DEV-09",
            "split": "dev",
            "mode": "direct",
            "label": "Cơm chay ở Q1 dưới 95k (ưu tiên review sạch & giá tốt)",
            "searchContext": _ctx(mode="direct", query="cơm chay", center=q1, radius_km=4.0, per_person=95000),
            "relevance": {"eval-chay-tinh-tam": 3, "la-xanh-bistro": 2, "chay-an-lac": 1},
        },
        {
            "id": "DIR-DEV-10",
            "split": "dev",
            "mode": "direct",
            "label": "Bún Huế chay ở Q1 ngân sách 85k",
            "searchContext": _ctx(mode="direct", query="bún Huế chay", center=q1, radius_km=4.0, per_person=85000),
            "relevance": {"eval-chay-tinh-tam": 3, "la-xanh-bistro": 1},
        },
        {
            "id": "DIR-DEV-11",
            "split": "dev",
            "mode": "direct",
            "label": "Lẩu hải sản Bình Thạnh cho nhóm 4 người ngân sách 150k/người",
            "searchContext": _ctx(mode="direct", query="lẩu hải sản", center=bt, radius_km=5.0, per_person=150000, diner_count=4),
            "relevance": {"eval-lau-nuong-hoi-ngo": 3, "quan-nho-ven-song": 1},
        },
        {
            "id": "DIR-DEV-12",
            "split": "dev",
            "mode": "direct",
            "label": "Gỏi cuốn ăn nhẹ quanh Q3 dưới 60k",
            "searchContext": _ctx(mode="direct", query="gỏi cuốn", center=q3, radius_km=4.0, per_person=60000),
            "relevance": {"eval-goi-cuon-thanh-xuan": 3},
        },
        # --- DIRECT HOLDOUT TEST (6) ---
        {
            "id": "DIR-TEST-01",
            "split": "test",
            "mode": "direct",
            "label": "Holdout: Bún bò quanh Q1 buổi tối 19:30 dưới 90k",
            "searchContext": _ctx(mode="direct", query="bún bò", center=q1, radius_km=6.0, per_person=90000, time="19:30", open_now=True),
            "relevance": {"quan-goc-hue": 3, "bun-bo-ba-nam": 1, "eval-bun-bo-hem-nho": 0},
        },
        {
            "id": "DIR-TEST-02",
            "split": "test",
            "mode": "direct",
            "label": "Holdout: Phở mở cửa buổi trưa 12:30 quanh Q1",
            "searchContext": _ctx(mode="direct", query="phở", center=q1, radius_km=5.0, per_person=85000, time="12:30", open_now=True),
            "relevance": {"eval-pho-gia-truyen-q1": 3, "pho-sang-mai": 0},
        },
        {
            "id": "DIR-TEST-03",
            "split": "test",
            "mode": "direct",
            "label": "Holdout: Cơm gà / cơm sườn Q3 ngân sách 100k",
            "searchContext": _ctx(mode="direct", query="cơm sườn", center=q3, radius_km=4.0, per_person=100000),
            "relevance": {"com-tam-pho": 3, "eval-com-tam-dem-sg": 3, "bep-nha-an": 2},
        },
        {
            "id": "DIR-TEST-04",
            "split": "test",
            "mode": "direct",
            "label": "Holdout: Cơm chay không giới hạn ngân sách ở Q1 từ 4.5 sao",
            "searchContext": _ctx(mode="direct", query="cơm chay", center=q1, radius_km=5.0, per_person=None, min_rating=4.5),
            "relevance": {"eval-chay-tinh-tam": 3, "la-xanh-bistro": 2, "chay-an-lac": 1},
        },
        {
            "id": "DIR-TEST-05",
            "split": "test",
            "mode": "direct",
            "label": "Holdout: Mì Quảng gà quanh Q5 ngân sách 75k",
            "searchContext": _ctx(mode="direct", query="mì Quảng gà", center=q5, radius_km=5.0, per_person=75000),
            "relevance": {"eval-mi-quang-hoi-pho": 3, "mi-quang-song-thu": 1},
        },
        {
            "id": "DIR-TEST-06",
            "split": "test",
            "mode": "direct",
            "label": "Holdout: Bánh bèo / món Huế ở Q1 dưới 70k",
            "searchContext": _ctx(mode="direct", query="bánh bèo", center=q1, radius_km=4.0, per_person=70000),
            "relevance": {"quan-goc-hue": 3},
        },
        # ================= RECOMMENDATION: 12 DEV + 6 TEST =================
        {
            "id": "REC-DEV-01",
            "split": "dev",
            "mode": "recommendation",
            "label": "Trưa ăn nhanh cơm Việt ở Q3 dưới 75k",
            "searchContext": _ctx(mode="recommendation", query=None, center=q3, radius_km=4.0, per_person=75000, cuisines=["com-viet"], occasion="an-trua-nhanh", time="12:00", open_now=True),
            "relevance": {"com-tam-pho": 3, "eval-goi-cuon-thanh-xuan": 2, "quan-goc-hue": 2},
        },
        {
            "id": "REC-DEV-02",
            "split": "dev",
            "mode": "recommendation",
            "label": "Quán chay yên tĩnh lịch sự ở Q1 dưới 100k",
            "searchContext": _ctx(mode="recommendation", query=None, center=q1, radius_km=5.0, per_person=100000, cuisines=["mon-chay"], flavors=["khong-gian-yen-tinh", "thanh-dam"], occasion="gap-go-lich-su"),
            "relevance": {"eval-chay-tinh-tam": 3, "la-xanh-bistro": 2, "chay-an-lac": 1},
        },
        {
            "id": "REC-DEV-03",
            "split": "dev",
            "mode": "recommendation",
            "label": "Đi nhóm 4 người nướng & lẩu ở Bình Thạnh 150k/người",
            "searchContext": _ctx(mode="recommendation", query=None, center=bt, radius_km=5.0, per_person=150000, diner_count=4, cuisines=["mon-nuong-lau"], flavors=["dam-da"], occasion="hop-nhom-ban"),
            "relevance": {"eval-lau-nuong-hoi-ngo": 3, "bep-nha-an": 2, "quan-nho-ven-song": 1},
        },
        {
            "id": "REC-DEV-04",
            "split": "dev",
            "mode": "recommendation",
            "label": "Bữa sáng món nước không cay ở Q1 dưới 80k",
            "searchContext": _ctx(mode="recommendation", query=None, center=q1, radius_km=4.0, per_person=80000, cuisines=["mon-nuoc"], flavors=["khong-cay"], occasion="an-mot-minh", time="08:00", open_now=True),
            "relevance": {"eval-pho-gia-truyen-q1": 3, "pho-sang-mai": 2, "quan-goc-hue": 1},
        },
        {
            "id": "REC-DEV-05",
            "split": "dev",
            "mode": "recommendation",
            "label": "Món nước đậm đà vị Huế ở Q1 dưới 85k",
            "searchContext": _ctx(mode="recommendation", query=None, center=q1, radius_km=4.0, per_person=85000, cuisines=["mon-nuoc"], flavors=["dam-da"]),
            "relevance": {"quan-goc-hue": 3, "eval-pho-gia-truyen-q1": 2, "eval-bun-bo-hem-nho": 2},
        },
        {
            "id": "REC-DEV-06",
            "split": "dev",
            "mode": "recommendation",
            "label": "Ăn vặt gỏi cuốn thanh đạm ít dầu mỡ ở Q3 dưới 65k",
            "searchContext": _ctx(mode="recommendation", query=None, center=q3, radius_km=4.0, per_person=65000, cuisines=["an-vat-cuon"], flavors=["thanh-dam", "it-dau-mo"], occasion="an-trua-nhanh"),
            "relevance": {"eval-goi-cuon-thanh-xuan": 3, "com-tam-pho": 2, "eval-bun-bo-hem-nho": 2},
        },
        {
            "id": "REC-DEV-07",
            "split": "dev",
            "mode": "recommendation",
            "label": "Cold-start xác nhận ở Q1 bán kính 3km dưới 85k",
            "searchContext": _ctx(mode="recommendation", query=None, center=q1, radius_km=3.0, per_person=85000, is_cold_start=True),
            "relevance": {"quan-goc-hue": 3, "eval-pho-gia-truyen-q1": 3, "eval-chay-tinh-tam": 3, "com-tam-pho": 2, "eval-com-tam-dem-sg": 2},
        },
        {
            "id": "REC-DEV-08",
            "split": "dev",
            "mode": "recommendation",
            "label": "Cold-start ở Q5 bán kính 3km dưới 75k",
            "searchContext": _ctx(mode="recommendation", query=None, center=q5, radius_km=3.0, per_person=75000, is_cold_start=True),
            "relevance": {"eval-mi-quang-hoi-pho": 3, "pho-sang-mai": 3, "com-tam-pho": 2, "mi-quang-song-thu": 1},
        },
        {
            "id": "REC-DEV-09",
            "split": "dev",
            "mode": "recommendation",
            "label": "Bữa tối nhóm bạn ăn cơm Việt ở Q3 ngân sách 110k (cân nhắc review nghi vấn)",
            "searchContext": _ctx(mode="recommendation", query=None, center=q3, radius_km=4.0, per_person=110000, diner_count=4, cuisines=["com-viet"], occasion="hop-nhom-ban", time="19:00", open_now=True),
            "relevance": {"eval-com-tam-dem-sg": 3, "com-tam-pho": 3, "bep-nha-an": 2},
        },
        {
            "id": "REC-DEV-10",
            "split": "dev",
            "mode": "recommendation",
            "label": "Soft query 'mì' kết hợp món nước ở Q5 dưới 80k",
            "searchContext": _ctx(mode="recommendation", query="mì", center=q5, radius_km=4.0, per_person=80000, cuisines=["mon-nuoc"], flavors=["khong-cay"]),
            "relevance": {"eval-mi-quang-hoi-pho": 3, "pho-sang-mai": 2, "mi-quang-song-thu": 1},
        },
        {
            "id": "REC-DEV-11",
            "split": "dev",
            "mode": "recommendation",
            "label": "Ăn khuya 22:00 đang mở cửa quanh Q3 dưới 90k",
            "searchContext": _ctx(mode="recommendation", query=None, center=q3, radius_km=5.0, per_person=90000, cuisines=["com-viet", "mon-nuoc"], time="22:00", open_now=True),
            "relevance": {"eval-com-tam-dem-sg": 3, "eval-pho-gia-truyen-q1": 3},
        },
        {
            "id": "REC-DEV-12",
            "split": "dev",
            "mode": "recommendation",
            "label": "Không gian yên tĩnh có món chay từ 4.5 sao ở Q1",
            "searchContext": _ctx(mode="recommendation", query=None, center=q1, radius_km=5.0, per_person=110000, cuisines=["mon-chay"], flavors=["co-mon-chay", "khong-gian-yen-tinh"], min_rating=4.5),
            "relevance": {"eval-chay-tinh-tam": 3, "la-xanh-bistro": 2, "chay-an-lac": 1},
        },
        # --- RECOMMENDATION HOLDOUT TEST (6) ---
        {
            "id": "REC-TEST-01",
            "split": "test",
            "mode": "recommendation",
            "label": "Holdout: Ăn trưa văn phòng nhanh gọn dưới 70k ở Q3",
            "searchContext": _ctx(mode="recommendation", query=None, center=q3, radius_km=3.5, per_person=70000, cuisines=["com-viet", "an-vat-cuon"], flavors=["thanh-dam"], occasion="an-trua-nhanh", time="12:00", open_now=True),
            "relevance": {"eval-goi-cuon-thanh-xuan": 3, "com-tam-pho": 3, "eval-bun-bo-hem-nho": 2},
        },
        {
            "id": "REC-TEST-02",
            "split": "test",
            "mode": "recommendation",
            "label": "Holdout: Tối hẹn gặp lịch sự món chay thanh đạm Q1 dưới 95k",
            "searchContext": _ctx(mode="recommendation", query=None, center=q1, radius_km=4.5, per_person=95000, cuisines=["mon-chay"], flavors=["thanh-dam", "khong-gian-yen-tinh"], occasion="gap-go-lich-su", time="19:00", open_now=True),
            "relevance": {"eval-chay-tinh-tam": 3, "la-xanh-bistro": 2, "chay-an-lac": 1},
        },
        {
            "id": "REC-TEST-03",
            "split": "test",
            "mode": "recommendation",
            "label": "Holdout: Cold-start xác nhận buổi tối 19:30 quanh Q3 dưới 90k",
            "searchContext": _ctx(mode="recommendation", query=None, center=q3, radius_km=3.5, per_person=90000, is_cold_start=True, time="19:30", open_now=True),
            "relevance": {"eval-com-tam-dem-sg": 3, "com-tam-pho": 3, "eval-pho-gia-truyen-q1": 3, "quan-goc-hue": 3, "eval-chay-tinh-tam": 2},
        },
        {
            "id": "REC-TEST-04",
            "split": "test",
            "mode": "recommendation",
            "label": "Holdout: Món nước buổi sáng quanh Q5 không cay dưới 70k",
            "searchContext": _ctx(mode="recommendation", query=None, center=q5, radius_km=4.5, per_person=70000, cuisines=["mon-nuoc"], flavors=["khong-cay"], time="08:00", open_now=True),
            "relevance": {"pho-sang-mai": 3, "eval-mi-quang-hoi-pho": 3, "eval-pho-gia-truyen-q1": 2},
        },
        {
            "id": "REC-TEST-05",
            "split": "test",
            "mode": "recommendation",
            "label": "Holdout: Liên hoan nhóm 6 người lẩu hải sản đậm đà Bình Thạnh 150k/người",
            "searchContext": _ctx(mode="recommendation", query="lẩu", center=bt, radius_km=6.0, per_person=150000, diner_count=6, cuisines=["mon-nuong-lau"], flavors=["dam-da"], occasion="hop-nhom-ban", time="19:30", open_now=True),
            "relevance": {"eval-lau-nuong-hoi-ngo": 3, "bep-nha-an": 2, "quan-nho-ven-song": 1},
        },
        {
            "id": "REC-TEST-06",
            "split": "test",
            "mode": "recommendation",
            "label": "Holdout: Món nước đậm vị ở Q1 ngân sách rộng 110k từ 4.5 sao",
            "searchContext": _ctx(mode="recommendation", query=None, center=q1, radius_km=5.0, per_person=110000, cuisines=["mon-nuoc"], flavors=["dam-da"], min_rating=4.5),
            "relevance": {"quan-goc-hue": 3, "eval-pho-gia-truyen-q1": 2, "eval-mi-quang-hoi-pho": 2, "eval-bun-bo-co-lan": 1},
        },
    ]
    return contexts


def ensure_benchmark_json() -> Path:
    contexts = build_benchmark_36_contexts()
    BENCHMARK_JSON_PATH.write_text(
        json.dumps(contexts, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return BENCHMARK_JSON_PATH
