"""Deterministic Vietnamese request parser, mode decision table, and anti-hallucination validator for FINAL-01."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from app.data.contracts import BudgetMode, SearchContextDraft, SearchMode
from app.features.request_parser.schemas import AgentRawParseOutput


ALLOWED_CUISINES: tuple[str, ...] = (
    "mon-nuoc",
    "com-viet",
    "mon-chay",
    "mon-nuong-lau",
    "an-vat-cuon",
)

ALLOWED_FLAVORS: tuple[str, ...] = (
    "thanh-dam",
    "dam-da",
    "it-dau-mo",
    "khong-cay",
    "co-mon-chay",
    "khong-gian-yen-tinh",
)

ALLOWED_OCCASIONS: tuple[str, ...] = (
    "an-mot-minh",
    "an-trua-nhanh",
    "hop-nhom-ban",
    "gap-go-lich-su",
)

ALLOWED_TIMES: tuple[str, ...] = (
    "breakfast",
    "lunch",
    "dinner",
    "late-night",
)

ALLOWED_AREAS: tuple[str, ...] = (
    "all",
    "Quận 1",
    "Quận 3",
    "Quận 5",
    "Bình Thạnh",
)

FORBIDDEN_HALLUCINATED_KEYS: frozenset[str] = frozenset(
    {
        "lat",
        "lng",
        "latitude",
        "longitude",
        "coordinates",
        "searchCenter",
        "search_center",
        "userLocation",
        "user_location",
        "routeOrigin",
        "route_origin",
        "restaurantId",
        "restaurant_id",
        "restaurantIds",
        "restaurant_ids",
        "menu",
        "menuItems",
        "menu_items",
        "dishPrices",
        "dish_prices",
        "consent",
        "locationGps",
        "location_gps",
        "eatingHistory",
        "eating_history",
    }
)

# Ordered longest-first so "bún bò huế" matches before "bún bò" and "cơm gà hội an" before "cơm gà"
SPECIFIC_DISH_LEXICON: tuple[tuple[str, str], ...] = (
    ("bun bo hue", "bún bò Huế"),
    ("bun hue chay", "bún Huế chay"),
    ("com ga hoi an", "cơm gà Hội An"),
    ("com tam suon bi", "cơm tấm sườn bì"),
    ("com tam suon", "cơm tấm sườn"),
    ("com tam ga", "cơm tấm gà"),
    ("bun bo tai", "bún bò tái"),
    ("bun bo", "bún bò"),
    ("com tam", "cơm tấm"),
    ("com ga", "cơm gà"),
    ("com suon", "cơm sườn"),
    ("com chay", "cơm chay"),
    ("com van phong", "cơm văn phòng"),
    ("mi quang ga", "mì Quảng gà"),
    ("mi quang", "mì Quảng"),
    ("pho tai", "phở tái"),
    ("pho bo", "phở bò"),
    ("pho ga", "phở gà"),
    ("pho", "phở"),
    ("banh canh", "bánh canh"),
    ("banh beo", "bánh bèo"),
    ("banh mi", "bánh mì"),
    ("hu tieu", "hủ tiếu"),
    ("goi cuon", "gỏi cuốn"),
    ("bun cha", "bún chả"),
    ("bun dau", "bún đậu"),
    ("bun rieu", "bún riêu"),
    ("lau thai", "lẩu Thái"),
    ("lau hai san", "lẩu hải sản"),
    ("mi cay", "mì cay"),
    ("chao long", "cháo lòng"),
    ("pizza", "pizza"),
    ("sushi", "sushi"),
    ("ramen", "ramen"),
)

BROAD_DISH_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("hai san", "hải sản"),
    ("do chay", "món chay"),
    ("mon chay", "món chay"),
    ("do nuong", "đồ nướng"),
    ("lau", "lẩu"),
    ("bun", "bún"),
    ("com", "cơm"),
)

COLD_START_PATTERNS: tuple[str, ...] = (
    "chua co uu tien",
    "khong co uu tien",
    "an gi cung duoc",
    "sao cung duoc",
    "goi y dai",
    "tuy he thong",
    "nguoi moi",
    "chua biet thich gi",
    "khong ken an",
    "cold start",
    "cold-start",
)

RECOMMENDATION_MARKERS: tuple[str, ...] = (
    "an gi",
    "chua biet an",
    "goi y",
    "tu van",
    "de xuat",
    "nen an",
    "doi gio",
    "mon nao hop",
    "quan nao hop",
    "quan nao ngon",
    "khong biet an gi",
    "chua nghi ra",
)

DIRECT_MARKERS: tuple[str, ...] = (
    "tim quan",
    "quan nao ban",
    "quan ban",
    "cho ban",
    "tiem ",
    "muon an mon",
    "them ",
    "kiem quan",
    "tim cho an",
    "tim mon",
    "muon di an ",
)

AMBIGUOUS_MIXED_MARKERS: tuple[str, ...] = (
    "hoac mon khac",
    "hoac mon gi khac",
    "hay an gi khac",
    "hoac goi y",
    "hay goi y",
    "cung duoc hoac",
    "phan van giua",
    "chua chot",
    "hoac gi do khac",
    "hay mon khac",
)

NEGATION_TRIGGERS: tuple[str, ...] = (
    "khong an ",
    "khong muon an ",
    "khong thich ",
    "dung goi y ",
    "dung tim ",
    "tranh ",
    "di ung ",
    "ngan ",
    "tru ",
)

CUISINE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "mon-nuoc": ("mon nuoc", "nuoc dung", "bun", "pho", "mi quang", "hu tieu", "banh canh"),
    "com-viet": ("com viet", "mon viet", "am thuc viet", "com tam", "com ga", "com suon", "com van phong"),
    "mon-chay": ("mon chay", "do chay", "an chay", "chay", "thuan chay", "vegan"),
    "mon-nuong-lau": ("nuong", "lau", "hai san", "bbq"),
    "an-vat-cuon": ("goi cuon", "an vat", "an nhe", "banh beo", "cuon"),
}

FLAVOR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "thanh-dam": ("thanh dam", "nhe bung", "de an", "nhe nhang", "healthy"),
    "dam-da": ("dam da", "cay", "vi hue", "dam vi"),
    "it-dau-mo": ("it dau mo", "khong dau mo", "it beo", "khong ngat"),
    "khong-cay": ("khong cay", "khong an cay", "it cay", "dung cay"),
    "co-mon-chay": ("co mon chay", "co lua chon chay", "chay"),
    "khong-gian-yen-tinh": ("yen tinh", "lich su", "rieng tu", "it on", "thoai mai", "lam viec"),
}

OCCASION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "an-mot-minh": ("mot minh", "1 minh", "di le", "tu an"),
    "an-trua-nhanh": ("an nhanh", "gio nghi", "trua nhanh", "nhanh gon", "van phong"),
    "hop-nhom-ban": ("nhom ban", "di nhom", "ca nhom", "gia dinh", "dong nguoi", "lien hoan", "hop nhom", "dong nghiep"),
    "gap-go-lich-su": ("lich su", "hen ho", "tiep khach", "doi tac", "yen tinh"),
}

TIME_KEYWORDS: dict[str, tuple[str, ...]] = {
    "breakfast": ("bua sang", "an sang", "buoi sang", "diem tam", "sang nay"),
    "lunch": ("bua trua", "an trua", "buoi trua", "trua nay", "gio nghi trua"),
    "dinner": ("bua toi", "an toi", "buoi toi", "toi nay", "chieu toi"),
    "late-night": ("an khuya", "an dem", "khuya nay", "sau 21h", "sau 9h toi", "dem muo"),
}

AREA_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\b(?:quan\s*1|q\.?\s*1)\b", "Quận 1"),
    (r"\b(?:quan\s*3|q\.?\s*3)\b", "Quận 3"),
    (r"\b(?:quan\s*5|q\.?\s*5)\b", "Quận 5"),
    (r"\bbinh\s+thanh\b", "Bình Thạnh"),
    (r"\btrung\s+tam\b", "all"),
)


def normalize_vi_text(value: str | None) -> str:
    """Lowercase and remove Vietnamese diacritics for reliable pattern matching."""

    if not value:
        return ""
    lowered = value.strip().lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", lowered)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(stripped.split())


def _contains_phrase(norm_text: str, phrase: str) -> bool:
    escaped = re.escape(phrase.strip())
    return bool(re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", norm_text))


def _extract_negated_clauses(norm_text: str) -> tuple[list[str], str]:
    """Split out negated spans so negated dishes/flavors are never extracted as positive intent."""

    negated_terms: list[str] = []
    positive_text = norm_text

    # Split on clause boundaries while keeping punctuation markers
    clauses = re.split(r"[,.;!?]+|\b(?:nhung|nhung ma|con lai|ma)\b", norm_text)
    kept_clauses: list[str] = []

    for clause in clauses:
        clause_clean = clause.strip()
        if not clause_clean:
            continue

        matched_trigger = None
        trigger_pos = -1
        for trigger in NEGATION_TRIGGERS:
            idx = clause_clean.find(trigger)
            if idx != -1 and (trigger_pos == -1 or idx < trigger_pos):
                trigger_pos = idx
                matched_trigger = trigger

        if matched_trigger is not None:
            before = clause_clean[:trigger_pos].strip()
            after = clause_clean[trigger_pos + len(matched_trigger) :].strip()
            if before:
                kept_clauses.append(before)
            if after:
                # Extract dish or flavor terms mentioned inside the negated part
                found_in_neg = False
                for norm_dish, display_dish in SPECIFIC_DISH_LEXICON + BROAD_DISH_CATEGORIES:
                    if _contains_phrase(after, norm_dish):
                        if not any(
                            norm_dish in normalize_vi_text(existing)
                            for existing in negated_terms
                        ):
                            negated_terms.append(display_dish)
                        found_in_neg = True
                for flavor_term in ("cay", "dau mo", "beo", "man", "ngot"):
                    if _contains_phrase(after, flavor_term):
                        if flavor_term not in negated_terms:
                            negated_terms.append(flavor_term)
                        found_in_neg = True
                if not found_in_neg:
                    snippet = " ".join(after.split()[:4])
                    if snippet and snippet not in negated_terms:
                        negated_terms.append(snippet)
        else:
            kept_clauses.append(clause_clean)

    positive_text = " , ".join(kept_clauses)
    return negated_terms, positive_text


def _extract_diner_count(norm_text: str) -> int | None:
    if any(_contains_phrase(norm_text, p) for p in ("mot minh", "1 minh", "di le")):
        return 1
    if any(_contains_phrase(norm_text, p) for p in ("cap doi", "hai nguoi", "hai dua")):
        return 2
    if any(_contains_phrase(norm_text, p) for p in ("ba nguoi", "ba dua")):
        return 3
    if any(_contains_phrase(norm_text, p) for p in ("bon nguoi", "tu nguoi", "bon dua")):
        return 4

    match = re.search(
        r"\b(\d{1,2})\s*(?:nguoi|ban|dua|khach|thanh vien|suat)\b",
        norm_text,
    )
    if match:
        val = int(match.group(1))
        if 1 <= val <= 50:
            return val

    match_group = re.search(r"\b(?:nhom|ban|di)\s+(\d{1,2})\b", norm_text)
    if match_group:
        val = int(match_group.group(1))
        if 1 <= val <= 50:
            return val

    return None


def _extract_budget(norm_text: str, diner_count: int | None) -> tuple[int | None, BudgetMode | None]:
    # Pattern 1a: "1tr2", "2tr5"
    amount: int | None = None
    tr_compact = re.search(r"\b(\d+)\s*tr\s*(\d+)\b", norm_text)
    tr_match = re.search(r"\b(\d+)(?:[.,](\d+))?\s*(?:tr|trieu)\b", norm_text)
    if tr_compact:
        whole = int(tr_compact.group(1))
        frac = tr_compact.group(2)
        amount = int(round(float(f"{whole}.{frac}") * 1_000_000))
    elif tr_match:
        whole = int(tr_match.group(1))
        frac = tr_match.group(2)
        if frac:
            amount = int(round(float(f"{whole}.{frac}") * 1_000_000))
        else:
            amount = whole * 1_000_000
    else:
        # Pattern 2: "80k", "120 nghin", "90 ngan"
        k_match = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(?:k|nghin|ngan)\b", norm_text)
        if k_match:
            raw_num = float(k_match.group(1).replace(",", "."))
            amount = int(round(raw_num * 1_000))
        else:
            # Pattern 3: "100.000", "120,000", "150000d", "80000 vnd"
            vnd_match = re.search(
                r"\b(\d{2,3}(?:[.,]\d{3})+|\d{5,7})\s*(?:d|dong|vnd)?\b",
                norm_text,
            )
            if vnd_match:
                digits = re.sub(r"[.,]", "", vnd_match.group(1))
                amount = int(digits)

    if amount is None or amount < 10_000 or amount > 10_000_000:
        return None, None

    if any(
        phrase in norm_text
        for phrase in ("/nguoi", "moi nguoi", "1 nguoi", "mot nguoi", "dau nguoi", "per person")
    ):
        return amount, BudgetMode.PER_PERSON

    if any(
        phrase in norm_text
        for phrase in ("tong", "ca ban", "ca nhom", "het khoang", "tong cong", "total")
    ):
        return amount, BudgetMode.TOTAL

    if diner_count is not None and diner_count >= 2 and amount >= 250_000:
        return amount, BudgetMode.TOTAL

    return amount, BudgetMode.PER_PERSON


def _extract_radius_km(norm_text: str) -> float | None:
    match = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(?:km|cay so)\b", norm_text)
    if match:
        val = float(match.group(1).replace(",", "."))
        if 0.2 <= val <= 20.0:
            return round(val, 2)

    m_match = re.search(r"\b(\d{3,4})\s*m\b", norm_text)
    if m_match:
        val = round(int(m_match.group(1)) / 1000.0, 2)
        if 0.2 <= val <= 20.0:
            return val

    if any(_contains_phrase(norm_text, p) for p in ("gan day", "di bo", "sat ben")):
        return 2.0

    return None


def _extract_min_rating(norm_text: str) -> float | None:
    match = re.search(r"\b([34](?:[.,]\d)?|5(?:[.,]0)?)\s*(?:sao|\*)\b", norm_text)
    if match:
        val = float(match.group(1).replace(",", "."))
        if 0.0 <= val <= 5.0:
            return val
    match_rating = re.search(r"rating\s*(?:tu|tren|>=)?\s*([34](?:[.,]\d)?|5)", norm_text)
    if match_rating:
        val = float(match_rating.group(1).replace(",", "."))
        if 0.0 <= val <= 5.0:
            return val
    return None


def _extract_open_now(norm_text: str) -> bool | None:
    if any(
        phrase in norm_text
        for phrase in ("dang mo", "mo cua", "mo bay gio", "open now", "con mo")
    ):
        return True
    return None


def _extract_area(norm_text: str) -> str | None:
    for pattern, label in AREA_PATTERNS:
        if re.search(pattern, norm_text):
            return label
    return None


def _extract_time(norm_text: str) -> str | None:
    for time_id, keywords in TIME_KEYWORDS.items():
        if any(_contains_phrase(norm_text, kw) for kw in keywords):
            return time_id
    return None


def _extract_positive_dishes(positive_text: str) -> list[str]:
    found: list[str] = []
    for norm_dish, display_dish in SPECIFIC_DISH_LEXICON:
        if _contains_phrase(positive_text, norm_dish):
            # Avoid duplicate substring matches like "bún bò" after "bún bò Huế"
            if not any(norm_dish in normalize_vi_text(existing) for existing in found):
                found.append(display_dish)
    return found


def _extract_broad_categories(positive_text: str) -> list[str]:
    found: list[str] = []
    for norm_cat, display_cat in BROAD_DISH_CATEGORIES:
        if _contains_phrase(positive_text, norm_cat):
            if display_cat not in found:
                found.append(display_cat)
    return found


def _extract_cuisines_and_flavors(
    positive_text: str,
    norm_full_text: str,
    negated_terms: list[str],
) -> tuple[list[str], list[str], str | None]:
    cuisines: list[str] = []
    flavors: list[str] = []
    occasion: str | None = None

    for cuisine_id, keywords in CUISINE_KEYWORDS.items():
        if any(_contains_phrase(positive_text, kw) for kw in keywords):
            cuisines.append(cuisine_id)

    for flavor_id, keywords in FLAVOR_KEYWORDS.items():
        if flavor_id == "khong-cay":
            if any(_contains_phrase(norm_full_text, kw) for kw in keywords) or "cay" in negated_terms:
                flavors.append(flavor_id)
        elif flavor_id == "it-dau-mo":
            if any(_contains_phrase(norm_full_text, kw) for kw in keywords) or "dau mo" in negated_terms:
                flavors.append(flavor_id)
        elif flavor_id == "dam-da":
            has_no_spicy = "khong-cay" in flavors or any(
                _contains_phrase(norm_full_text, kw) for kw in FLAVOR_KEYWORDS["khong-cay"]
            )
            if ("cay" in negated_terms or has_no_spicy) and not _contains_phrase(positive_text, "dam da"):
                continue
            if any(_contains_phrase(positive_text, kw) for kw in keywords):
                flavors.append(flavor_id)
        else:
            if any(_contains_phrase(positive_text, kw) for kw in keywords):
                flavors.append(flavor_id)

    for occ_id, keywords in OCCASION_KEYWORDS.items():
        if any(_contains_phrase(positive_text, kw) for kw in keywords):
            occasion = occ_id
            break

    return cuisines, flavors, occasion


@dataclass(slots=True)
class SanitizedParseOutcome:
    """Validated SearchContextDraft plus diagnostics and clarifying questions."""

    draft: SearchContextDraft
    extracted_fields: list[str] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    clarification_questions: list[str] = field(default_factory=list)
    confidence: float = 0.8
    parse_status: str = "ready"
    warnings: list[str] = field(default_factory=list)


def _compute_extracted_and_missing(
    draft: SearchContextDraft,
    clarification_questions: list[str],
) -> tuple[list[str], list[str], list[str]]:
    extracted: list[str] = []
    missing: list[str] = []
    questions = list(clarification_questions)

    if draft.mode is not None:
        extracted.append("mode")
    else:
        missing.append("mode")

    if draft.query:
        extracted.append("query")
    if draft.cuisines:
        extracted.append("cuisines")
    if draft.flavors:
        extracted.append("flavors")
    if draft.occasion:
        extracted.append("occasion")
    if draft.time:
        extracted.append("time")
    if draft.area_preference:
        extracted.append("areaPreference")
    if draft.radius_km is not None:
        extracted.append("radiusKm")
    if draft.budget_amount is not None:
        extracted.append("budget")
    if draft.diner_count is not None:
        extracted.append("dinerCount")
    if draft.min_rating is not None:
        extracted.append("minRating")
    if draft.open_now is not None:
        extracted.append("openNow")
    if draft.is_cold_start_candidate:
        extracted.append("isColdStartCandidate")
    if draft.negated_terms:
        extracted.append("negatedTerms")

    if draft.mode == SearchMode.DIRECT and not draft.query:
        missing.append("query")
        q = "Bạn muốn tìm cụ thể món hoặc loại món nào?"
        if q not in questions:
            questions.append(q)

    if draft.mode is None:
        if draft.query and (draft.cuisines or draft.flavors):
            q = f"Bạn muốn tìm đúng quán có món '{draft.query}' (Tìm theo món) hay để hệ thống gợi ý mở theo khẩu vị (Gợi ý món)?"
        elif draft.negated_terms and not draft.query and not draft.cuisines:
            q = "Bạn muốn hệ thống gợi ý món khác phù hợp hay bạn đã có tên món cụ thể muốn tìm?"
        else:
            q = "Bạn đã có món cụ thể muốn tìm (Tìm theo món) hay muốn hệ thống gợi ý theo sở thích/ngữ cảnh (Gợi ý món)?"
        if q not in questions:
            questions.insert(0, q)

    if draft.mode == SearchMode.RECOMMENDATION:
        if (
            not draft.cuisines
            and not draft.flavors
            and not draft.query
            and not draft.is_cold_start_candidate
        ):
            missing.append("preferences")
            q = "Bạn thích nhóm món hoặc khẩu vị nào, hay muốn chạy gợi ý người dùng mới (Cold-start)?"
            if q not in questions:
                questions.append(q)

    # Cap at maximum 3 concise clarification questions (FINAL-01 spec)
    return extracted, missing, questions[:3]


def parse_vietnamese_request_deterministically(
    text: str,
    *,
    entry_mode_hint: SearchMode | None = None,
) -> SanitizedParseOutcome:
    """Deterministic rule-based Vietnamese parser implementing the FINAL-01 decision table."""

    norm_full = normalize_vi_text(text)
    negated_terms, positive_text = _extract_negated_clauses(norm_full)

    positive_dishes = _extract_positive_dishes(positive_text)
    broad_categories = _extract_broad_categories(positive_text)
    cuisines, flavors, occasion = _extract_cuisines_and_flavors(
        positive_text,
        norm_full,
        negated_terms,
    )
    diner_count = _extract_diner_count(norm_full)
    budget_amount, budget_mode = _extract_budget(norm_full, diner_count)
    radius_km = _extract_radius_km(norm_full)
    min_rating = _extract_min_rating(norm_full)
    open_now = _extract_open_now(norm_full)
    area_preference = _extract_area(norm_full)
    time_slot = _extract_time(norm_full)

    is_cold_start = any(_contains_phrase(norm_full, p) for p in COLD_START_PATTERNS)
    has_rec_marker = any(_contains_phrase(norm_full, p) for p in RECOMMENDATION_MARKERS)
    has_direct_marker = any(_contains_phrase(norm_full, p) for p in DIRECT_MARKERS)
    has_mixed_ambiguous = any(_contains_phrase(norm_full, p) for p in AMBIGUOUS_MIXED_MARKERS)

    # Check if user explicitly asks to choose between two different dishes ("bún bò hay phở")
    has_multiple_competing_dishes = len(positive_dishes) >= 2 and bool(
        re.search(r"\b(?:hay|hoac)\b", positive_text)
    )

    mode: SearchMode | None = None
    query: str | None = None
    clarification_questions: list[str] = []
    confidence = 0.86

    # Decision table (P0-03)
    if has_mixed_ambiguous or has_multiple_competing_dishes:
        mode = None
        query = positive_dishes[0] if positive_dishes else (broad_categories[0] if broad_categories else None)
        confidence = 0.48
        if has_multiple_competing_dishes:
            clarification_questions.append(
                f"Bạn muốn tìm quán cho món '{positive_dishes[0]}', món '{positive_dishes[1]}', hay để hệ thống gợi ý mở?"
            )
    elif is_cold_start and not positive_dishes:
        mode = SearchMode.RECOMMENDATION
        query = None
        cuisines = []
        flavors = []
        confidence = 0.90
    elif positive_dishes:
        if has_rec_marker and not has_direct_marker and (len(cuisines) >= 1 or len(flavors) >= 1):
            # Mixed specific dish + exploratory recommendation wording -> ambiguous unless clarified
            mode = None
            query = positive_dishes[0]
            confidence = 0.52
        else:
            mode = SearchMode.DIRECT
            query = positive_dishes[0]
            confidence = 0.92
    elif broad_categories and has_direct_marker and not has_rec_marker:
        mode = SearchMode.DIRECT
        query = broad_categories[0]
        confidence = 0.85
    elif has_rec_marker or cuisines or flavors or occasion:
        positive_flavors = [
            f
            for f in flavors
            if not (
                (f == "khong-cay" and "cay" in negated_terms and not has_rec_marker)
                or (f == "it-dau-mo" and "dau mo" in negated_terms and not has_rec_marker)
            )
        ]
        if negated_terms and not has_rec_marker and not cuisines and not positive_flavors:
            mode = None
            confidence = 0.45
        else:
            mode = SearchMode.RECOMMENDATION
            query = None
            confidence = 0.88 if (has_rec_marker or cuisines or positive_flavors) else 0.72
    else:
        # Purely contextual (e.g. "2 người ở Quận 1 tối nay") or purely negative ("không ăn cay") -> ambiguous
        mode = None
        confidence = 0.42

    # Entry mode hint can gently disambiguate ONLY when user typed a bare broad dish name in Direct Search
    if mode is None and entry_mode_hint == SearchMode.DIRECT and broad_categories and not has_mixed_ambiguous and not has_rec_marker:
        mode = SearchMode.DIRECT
        query = broad_categories[0]
        confidence = 0.80

    per_person_budget: int | None = None
    total_budget: int | None = None
    if budget_amount is not None:
        effective_diners = diner_count or 1
        if budget_mode == BudgetMode.TOTAL:
            total_budget = budget_amount
            per_person_budget = max(1, round(budget_amount / effective_diners))
        else:
            budget_mode = BudgetMode.PER_PERSON
            per_person_budget = budget_amount
            total_budget = budget_amount * effective_diners

    draft = SearchContextDraft(
        mode=mode,
        query=query,
        cuisines=cuisines,
        flavors=flavors,
        occasion=occasion,
        time=time_slot,
        area_preference=area_preference,
        radius_km=radius_km,
        budget_amount=budget_amount,
        budget_mode=budget_mode,
        per_person_budget=per_person_budget,
        total_budget=total_budget,
        diner_count=diner_count,
        min_rating=min_rating,
        open_now=open_now,
        is_cold_start_candidate=is_cold_start,
        negated_terms=negated_terms,
    )

    extracted, missing, questions = _compute_extracted_and_missing(draft, clarification_questions)
    parse_status = "needs_clarification" if (draft.mode is None or questions) else "ready"

    return SanitizedParseOutcome(
        draft=draft,
        extracted_fields=extracted,
        missing_fields=missing,
        clarification_questions=questions,
        confidence=confidence,
        parse_status=parse_status,
        warnings=[],
    )


def sanitize_and_validate_agent_output(
    raw_dict: dict[str, Any],
    original_text: str,
    *,
    entry_mode_hint: SearchMode | None = None,
) -> SanitizedParseOutcome:
    """Validate LLM parser JSON, strip forbidden hallucinated keys, and enforce mode invariants."""

    warnings: list[str] = []
    forbidden_found = sorted(k for k in raw_dict.keys() if k in FORBIDDEN_HALLUCINATED_KEYS)
    if forbidden_found:
        warnings.append(
            f"Đã loại bỏ các trường nhạy cảm/không được phép do Agent tự sinh: {', '.join(forbidden_found)}."
        )

    parsed = AgentRawParseOutput.model_validate(raw_dict)
    rule_baseline = parse_vietnamese_request_deterministically(
        original_text,
        entry_mode_hint=entry_mode_hint,
    )

    raw_mode = (parsed.mode or "").strip().lower() if parsed.mode else None
    mode: SearchMode | None
    if raw_mode == "direct":
        mode = SearchMode.DIRECT
    elif raw_mode == "recommendation":
        mode = SearchMode.RECOMMENDATION
    else:
        mode = None

    cuisines = [c for c in parsed.cuisines if c in ALLOWED_CUISINES]
    flavors = [f for f in parsed.flavors if f in ALLOWED_FLAVORS]
    occasion = parsed.occasion if parsed.occasion in ALLOWED_OCCASIONS else None
    time_slot = parsed.time if parsed.time in ALLOWED_TIMES else None
    area_preference = parsed.area_preference if parsed.area_preference in ALLOWED_AREAS else None
    radius_km = (
        round(float(parsed.radius_km), 2)
        if parsed.radius_km is not None and 0.2 <= float(parsed.radius_km) <= 20.0
        else None
    )
    diner_count = (
        int(parsed.diner_count)
        if parsed.diner_count is not None and 1 <= int(parsed.diner_count) <= 50
        else None
    )
    min_rating = (
        float(parsed.min_rating)
        if parsed.min_rating is not None and 0.0 <= float(parsed.min_rating) <= 5.0
        else None
    )
    budget_amount = (
        int(parsed.budget_amount)
        if parsed.budget_amount is not None and 10_000 <= int(parsed.budget_amount) <= 10_000_000
        else None
    )
    budget_mode = parsed.budget_mode if budget_amount is not None else None
    if budget_amount is not None and budget_mode is None:
        budget_mode = BudgetMode.PER_PERSON

    # Guardrail: Never allow negated dish to leak into query
    negated_terms = list(dict.fromkeys([*parsed.negated_terms, *rule_baseline.draft.negated_terms]))
    query = " ".join(parsed.query.strip().split()) if parsed.query and parsed.query.strip() else None
    if query and any(normalize_vi_text(query) == normalize_vi_text(neg) for neg in negated_terms):
        warnings.append(f"Đã loại bỏ món bị phủ định '{query}' khỏi trường query.")
        query = None

    # Guardrail P0-01: Direct mode without query cannot remain direct -> downgrade to needs_clarification
    if mode == SearchMode.DIRECT and not query:
        mode = None
        warnings.append("Agent chọn mode=direct nhưng không có query món ăn; chuyển sang yêu cầu làm rõ.")

    # Guardrail P0-04: Do not silently mark cold-start if user did not express no-preference
    is_cold_start = bool(parsed.is_cold_start_candidate and rule_baseline.draft.is_cold_start_candidate)

    per_person_budget: int | None = None
    total_budget: int | None = None
    if budget_amount is not None:
        effective_diners = diner_count or 1
        if budget_mode == BudgetMode.TOTAL:
            total_budget = budget_amount
            per_person_budget = max(1, round(budget_amount / effective_diners))
        else:
            per_person_budget = budget_amount
            total_budget = budget_amount * effective_diners

    draft = SearchContextDraft(
        mode=mode,
        query=query,
        cuisines=cuisines,
        flavors=flavors,
        occasion=occasion,
        time=time_slot,
        area_preference=area_preference,
        radius_km=radius_km,
        budget_amount=budget_amount,
        budget_mode=budget_mode,
        per_person_budget=per_person_budget,
        total_budget=total_budget,
        diner_count=diner_count,
        min_rating=min_rating,
        open_now=parsed.open_now,
        is_cold_start_candidate=is_cold_start,
        negated_terms=negated_terms,
    )

    clean_questions = [q.strip() for q in parsed.clarification_questions if q and q.strip()]
    extracted, missing, questions = _compute_extracted_and_missing(draft, clean_questions)
    confidence = (
        round(min(1.0, max(0.0, float(parsed.confidence))), 2)
        if parsed.confidence is not None
        else rule_baseline.confidence
    )
    parse_status = "needs_clarification" if (draft.mode is None or questions) else "ready"

    return SanitizedParseOutcome(
        draft=draft,
        extracted_fields=extracted,
        missing_fields=missing,
        clarification_questions=questions,
        confidence=confidence,
        parse_status=parse_status,
        warnings=warnings,
    )


# --------------------------------------------------------------------------------------
# FINAL-01 v2: rule-first merge + clarify guardrails (used with prompt final01-parse-v2)
# --------------------------------------------------------------------------------------

RULE_CONFIDENT_THRESHOLD = 0.80  # rule branches >= 0.80 are the "clear" rows of the decision table


@dataclass(slots=True)
class RuleIntentSignals:
    has_recommendation_marker: bool
    is_cold_start: bool
    structural_ambiguity: bool  # "A hay B" / "A hoặc gợi ý món khác"


def rule_intent_signals(text: str) -> RuleIntentSignals:
    norm_full = normalize_vi_text(text)
    _neg, positive_text = _extract_negated_clauses(norm_full)
    dishes = _extract_positive_dishes(positive_text)
    competing = len(dishes) >= 2 and bool(re.search(r"\b(?:hay|hoac)\b", positive_text))
    return RuleIntentSignals(
        has_recommendation_marker=any(_contains_phrase(norm_full, p) for p in RECOMMENDATION_MARKERS),
        is_cold_start=any(_contains_phrase(norm_full, p) for p in COLD_START_PATTERNS),
        structural_ambiguity=competing or any(_contains_phrase(norm_full, p) for p in AMBIGUOUS_MIXED_MARKERS),
    )


GENERIC_CLARIFY_QUESTION = "Bạn muốn tìm một món cụ thể, hay để hệ thống gợi ý theo khẩu vị/dịp ăn?"


def merge_agent_with_rule_v2(
    raw_dict: dict[str, Any],
    original_text: str,
    *,
    entry_mode_hint: SearchMode | None = None,
) -> SanitizedParseOutcome:
    """Combine LLM output with the rule parser (v2 policy).

    - Numeric/structured fields (budget, diners, radius, rating, openNow, area, time, cuisines,
      flavors, occasion) come from the rule parser when it found them; the LLM only fills gaps.
    - ``query``: LLM wins when it is a longer, more specific version of the rule query (e.g.
      "hủ tiếu Nam Vang" vs "hủ tiếu") or when the rule found none; never a negated term.
    - ``negatedTerms``: union of both.
    - Mode from the LLM, then clarify guardrails:
      G1 recommendation needs evidence (cuisines/flavors/occasion, a "gợi ý/ăn gì" marker or an
         explicit no-preference phrase); otherwise mode = null.
      G2 structural ambiguity detected by rules ("A hay B", "A hoặc gợi ý món khác") → mode = null.
      G3 direct without query → mode = null.
      Whenever the result is null and no question exists, a generic clarification question is added.
    """

    agent = sanitize_and_validate_agent_output(raw_dict, original_text, entry_mode_hint=entry_mode_hint)
    rule = parse_vietnamese_request_deterministically(original_text, entry_mode_hint=entry_mode_hint)
    sig = rule_intent_signals(original_text)
    a, r = agent.draft, rule.draft
    warnings = list(agent.warnings)

    def pick(rule_val: Any, agent_val: Any) -> Any:
        return rule_val if rule_val not in (None, [], "") else agent_val

    negated = list(dict.fromkeys([*r.negated_terms, *a.negated_terms]))
    neg_norm = {normalize_vi_text(n) for n in negated}

    query = r.query
    if a.query:
        aq, rq = normalize_vi_text(a.query), normalize_vi_text(r.query) if r.query else ""
        if aq not in neg_norm and (not rq or (rq in aq and len(aq) > len(rq))):
            query = a.query
    if query and normalize_vi_text(query) in neg_norm:
        query = None

    cuisines = r.cuisines or a.cuisines
    flavors = r.flavors or a.flavors
    occasion = pick(r.occasion, a.occasion)

    mode = a.mode
    if mode == SearchMode.RECOMMENDATION and not (
        cuisines or flavors or occasion or sig.has_recommendation_marker or sig.is_cold_start
    ):
        mode = None
        warnings.append("G1: Agent chọn recommendation nhưng câu không có sở thích/lời hỏi gợi ý; chuyển sang hỏi lại.")
    if mode is not None and sig.structural_ambiguity:
        mode = None
        warnings.append("G2: Câu phân vân giữa nhiều lựa chọn; chuyển sang hỏi lại.")
    if mode == SearchMode.DIRECT and not query:
        mode = None
        warnings.append("G3: direct nhưng không có món; chuyển sang hỏi lại.")
    if mode == SearchMode.RECOMMENDATION:
        query = None

    budget_amount, budget_mode = (r.budget_amount, r.budget_mode) if r.budget_amount is not None else (a.budget_amount, a.budget_mode)
    diner_count = pick(r.diner_count, a.diner_count)
    per_person = total = None
    if budget_amount is not None:
        eff = diner_count or 1
        if budget_mode == BudgetMode.TOTAL:
            total, per_person = budget_amount, max(1, round(budget_amount / eff))
        else:
            budget_mode = BudgetMode.PER_PERSON
            per_person, total = budget_amount, budget_amount * eff

    draft = SearchContextDraft(
        mode=mode,
        query=query,
        cuisines=list(cuisines),
        flavors=list(flavors),
        occasion=occasion,
        time=pick(r.time, a.time),
        area_preference=pick(r.area_preference, a.area_preference),
        radius_km=pick(r.radius_km, a.radius_km),
        budget_amount=budget_amount,
        budget_mode=budget_mode,
        per_person_budget=per_person,
        total_budget=total,
        diner_count=diner_count,
        min_rating=pick(r.min_rating, a.min_rating),
        open_now=pick(r.open_now, a.open_now),
        is_cold_start_candidate=bool(a.is_cold_start_candidate and sig.is_cold_start) or (rule.draft.is_cold_start_candidate and mode == SearchMode.RECOMMENDATION),
        negated_terms=negated,
    )
    questions = list(agent.clarification_questions) if mode is None else []
    if mode is None and not questions:
        questions = list(rule.clarification_questions) or [GENERIC_CLARIFY_QUESTION]
    extracted, missing, questions = _compute_extracted_and_missing(draft, questions)
    return SanitizedParseOutcome(
        draft=draft,
        extracted_fields=extracted,
        missing_fields=missing,
        clarification_questions=questions,
        confidence=agent.confidence,
        parse_status="needs_clarification" if (draft.mode is None or questions) else "ready",
        warnings=warnings,
    )
