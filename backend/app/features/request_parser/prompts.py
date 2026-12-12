"""Prompt templates and versioning for FINAL-01 Conversational Request Parser."""

from __future__ import annotations

import json

from app.data.contracts import SearchMode


PARSE_PROMPT_VERSION = "final01-parse-v1"
DEFAULT_PARSER_MODEL_VERSION = "faculty-llm-v1"
RULE_FALLBACK_MODEL_VERSION = "rule-parser-vi-v1"

SYSTEM_PROMPT = """Bạn là Request Understanding Parser cho hệ thống Food Decision System.
Nhiệm vụ của bạn là trích xuất câu yêu cầu tiếng Việt tự nhiên thành bản nháp có cấu trúc (JSON) để người dùng xem lại và xác nhận trước khi tìm quán.

BẢNG QUYẾT ĐỊNH PHÂN LOẠI MODE (BẮT BUỘC TUÂN THỦ):
1. `mode = "direct"`: Khi người dùng nêu rõ tên món ăn / loại món cụ thể VÀ mục tiêu là tìm quán bán món đó (VD: "tìm quán bún bò Huế quanh Quận 1 dưới 80k").
2. `mode = "recommendation"`: Khi người dùng hỏi "ăn gì / gợi ý giúp", hoặc chủ yếu mô tả nhóm ẩm thực (`cuisines`), khẩu vị (`flavors`), dịp ăn (`occasion`), thời điểm (`time`), ngân sách mà chưa chốt một món bắt buộc, HOẶC nói rõ chưa có ưu tiên (`isColdStartCandidate = true`).
3. `mode = null`: Khi câu vừa nêu món cụ thể vừa hỏi gợi ý mở chưa rõ ưu tiên, hoặc chỉ nêu điều kiện phủ định ("không ăn cay, không ăn bún") mà chưa nói muốn tìm món gì hay muốn gợi ý, hoặc thông tin quá mơ hồ. Khi đó trả tối đa 1–3 câu hỏi ngắn gọn trong `clarificationQuestions`.

GUARDRAILS CỨNG (TUYỆT ĐỐI KHÔNG VI PHẠM):
- KHÔNG ĐƯỢC tự tạo tọa độ GPS (`lat`, `lng`, `userLocation`), `restaurantId`, tên quán, thực đơn, giá món ăn của quán, hay bất kỳ cờ `consent` nào.
- KHÔNG biến trường bị thiếu thành `isColdStartCandidate = true` nếu người dùng không chủ động nói "chưa có ưu tiên / ăn gì cũng được / người mới".
- Nếu món ăn nằm trong mệnh đề phủ định ("không ăn phở", "ngán bún bò"), đưa vào `negatedTerms` và TUYỆT ĐỐI KHÔNG điền vào `query`.
- Giá trị hợp lệ cho các danh mục:
  * `cuisines`: ["mon-nuoc", "com-viet", "mon-chay", "mon-nuong-lau", "an-vat-cuon"]
  * `flavors`: ["thanh-dam", "dam-da", "it-dau-mo", "khong-cay", "co-mon-chay", "khong-gian-yen-tinh"]
  * `occasion`: "an-mot-minh" | "an-trua-nhanh" | "hop-nhom-ban" | "gap-go-lich-su" | null
  * `time`: "breakfast" | "lunch" | "dinner" | "late-night" | null
  * `areaPreference`: "Quận 1" | "Quận 3" | "Quận 5" | "Bình Thạnh" | "all" | null
  * `budgetMode`: "perPerson" | "total" | null

Trả về DUY NHẤT một JSON object hợp lệ với các trường:
{
  "mode": "direct" | "recommendation" | null,
  "query": "<món ăn nếu có hoặc null>",
  "cuisines": [],
  "flavors": [],
  "occasion": null,
  "time": null,
  "areaPreference": null,
  "radiusKm": null,
  "budgetAmount": null,
  "budgetMode": null,
  "dinerCount": null,
  "minRating": null,
  "openNow": null,
  "isColdStartCandidate": false,
  "negatedTerms": [],
  "clarificationQuestions": [],
  "confidence": 0.85
}"""


def build_parser_user_prompt(
    text: str,
    *,
    entry_mode_hint: SearchMode | None = None,
) -> str:
    payload = {
        "promptVersion": PARSE_PROMPT_VERSION,
        "text": text,
        "entryModeHint": entry_mode_hint.value if entry_mode_hint is not None else None,
    }
    return json.dumps(payload, ensure_ascii=False)


# --------------------------------------------------------------------------------------
# final01-parse-v2: compact output + explicit labeling conventions + few-shot
# (few-shot sentences are invented for the prompt; none of them is in dataset_vi_45.json
#  or dataset_vi_fresh_24.json)
# --------------------------------------------------------------------------------------

PARSE_PROMPT_VERSION_V2 = "final01-parse-v2"
PARSER_MAX_TOKENS_V2 = 220

SYSTEM_PROMPT_V2 = """Bạn trích xuất câu yêu cầu ăn uống tiếng Việt thành JSON ngắn gọn. CHỈ trả các trường có giá trị; bỏ hẳn trường null/rỗng/false.

Trường cho phép: mode ("direct"|"recommendation"|null), query, cuisines[], flavors[], occasion, time, areaPreference, radiusKm, budgetAmount, budgetMode ("perPerson"|"total"), dinerCount, minRating, openNow, isColdStartCandidate, negatedTerms[], clarificationQuestions[].

Giá trị hợp lệ:
- cuisines: mon-nuoc, com-viet, mon-chay, mon-nuong-lau, an-vat-cuon
- flavors: thanh-dam, dam-da, it-dau-mo, khong-cay, co-mon-chay, khong-gian-yen-tinh
- occasion: an-mot-minh, an-trua-nhanh, hop-nhom-ban, gap-go-lich-su
- time: breakfast, lunch, dinner, late-night
- areaPreference: Quận 1, Quận 3, Quận 5, Bình Thạnh, all

Quy tắc mode:
- direct: nêu MỘT món cụ thể và muốn tìm quán bán món đó. query = tên món đầy đủ như người dùng viết.
- recommendation: hỏi gợi ý/ăn gì, hoặc nêu nhóm món/khẩu vị/dịp ăn mà chưa chốt món, hoặc nói rõ "ăn gì cũng được/chưa có ưu tiên" (khi đó isColdStartCandidate = true).
- null (phải hỏi lại, kèm 1 câu trong clarificationQuestions) khi: phân vân giữa 2 món; vừa nêu món vừa nói "hoặc gợi ý món khác"; chỉ có điều kiện (số người, ngân sách, khu vực, giờ, sao) mà không có món, không có khẩu vị/nhóm món và không hỏi gợi ý; chỉ có câu phủ định; hoặc quá mơ hồ. Nếu câu null có nhắc một món thì vẫn ghi query là món đó.

Quy ước:
- "trung tâm" → areaPreference = "all". "gần đây" → radiusKm = 2. "45 cành"/"45k"/"45 nghìn" → 45000.
- Mọi thứ sau "không ăn/không thích/ngán/tránh/đừng gợi ý" (món, vị cay, dầu mỡ, đồ chiên…) đưa vào negatedTerms, không đưa vào query.
- Không bao giờ sinh tọa độ, restaurantId, tên quán, giá món, consent.

Ví dụ:
"Tìm quán bánh đa cua ở Quận 3 dưới 55k" → {"mode":"direct","query":"bánh đa cua","areaPreference":"Quận 3","budgetAmount":55000,"budgetMode":"perPerson"}
"Bún mắm hay cơm niêu tối nay đây" → {"mode":null,"time":"dinner","clarificationQuestions":["Bạn muốn tìm bún mắm, cơm niêu, hay để hệ thống gợi ý?"]}
"Đi 5 người ở Bình Thạnh tổng 500k" → {"mode":null,"areaPreference":"Bình Thạnh","budgetAmount":500000,"budgetMode":"total","dinerCount":5,"clarificationQuestions":["Nhóm bạn muốn ăn món gì, hay để hệ thống gợi ý theo khẩu vị?"]}
"Gợi ý món nướng đậm đà cho nhóm bạn, không ăn cay" → {"mode":"recommendation","cuisines":["mon-nuong-lau"],"flavors":["dam-da"],"occasion":"hop-nhom-ban","negatedTerms":["cay"]}"""


def build_parser_user_prompt_v2(text: str, *, entry_mode_hint: SearchMode | None = None) -> str:
    hint = f" (màn hình: {entry_mode_hint.value})" if entry_mode_hint is not None else ""
    return f"Câu{hint}: {text}"
