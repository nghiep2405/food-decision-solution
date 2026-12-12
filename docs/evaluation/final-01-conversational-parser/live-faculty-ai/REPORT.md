# FINAL-01 — Conversational Request Parser chạy bằng Faculty AI thật

- **Owner:** Nguyễn Trọng Trực · **Reviewer:** Nguyễn Thiên Vũ
- **Dataset:** `backend/app/features/request_parser/evaluation/dataset_vi_45.json`: 48 câu, giữ nguyên nhãn và cách chia hiện có
- **Model:** `Qwen-27B` (gateway LiteLLM định tuyến tới `openai/Qwen/Qwen3.8-27B`) · host `api-fit.hcmus.edu.vn` · `temperature=0` · `response_format=json_object`
- **Prompt:** `final01-parse-v1` (SHA-256 system prompt `4c88a23951c35018…`), cố định cho cả lần chạy
- **Thời điểm chạy (UTC):** 2026-12-11T07:58:06.778545+00:00 → 2026-12-11T08:04:46.090682+00:00
- **Số lượt:** 48/48 lượt gọi live (mỗi câu gọi đúng 1 lần). Lượt chưa chạy: không có
- **Cache gateway:** mọi lượt gửi `cache: {"no-cache": true}` để LiteLLM không trả lại kết quả đã cache. Số lượt trúng cache: **0**. Lần chạy đầu chưa tắt cache nên bị loại, file lưu ở `archive/` để đối chiếu và không dùng tính metric
- **Timeout:** lúc đánh giá cho phép tối đa 90.0 s để đo đúng độ trễ thật; cột *Cuối (prod)* áp lại timeout production 8 s của `FacultyRequestParserAgent`

## 1. Cách đọc 4 cột

| Cột | Ý nghĩa |
| :--- | :--- |
| **A. Rule/Fake (offline)** | `FakeRequestParserAgent` → rule parser `rule-parser-vi-v1`. Chạy lại để đối chiếu với baseline đã lưu: **khớp** (mode 97.92%, F1 98.93%, exact 95.83%). |
| **B. AI thô sau kiểm schema** | JSON của model chỉ qua `AgentRawParseOutput` và whitelist enum/khoảng giá trị, **không** có trợ giúp từ rule parser. Lượt lỗi gọi/JSON/schema bị tính là sai (vẫn nằm trong mẫu số). |
| **C. Cuối sau fallback (prod)** | Đúng đường production `RequestParserService`: guardrail (có dùng rule parser cho phủ định/cold-start) + fallback rule khi agent lỗi, **với timeout 8 s**. Lượt AI chậm hơn 8 s được coi là timeout nên dùng fallback. |
| **C′. Cuối, không giới hạn timeout** | Như C nhưng chờ AI trả lời hết. Cho thấy chất lượng AI + guardrail nếu tăng timeout. |

## 2. Bảng chỉ số (48 câu đã chạy live)

| Metric | A. Rule/Fake | B. AI thô + schema | C. Cuối (prod, timeout 8 s) | C′. Cuối (không timeout) |
| :--- | :---: | :---: | :---: | :---: |
| Mode accuracy | 97.92% | 81.25% | 95.83% | 81.25% |
| — nhóm `direct` | 100.00% | 100.00% | 100.00% | 100.00% |
| — nhóm `recommendation` | 93.75% | 93.75% | 100.00% | 93.75% |
| — nhóm `ambiguous` | 100.00% | 50.00% | 87.50% | 50.00% |
| Field precision | 99.46% | 96.05% | 97.84% | 96.15% |
| Field recall | 98.40% | 90.43% | 96.28% | 93.09% |
| Field F1 | 98.93% | 93.15% | 97.05% | 94.59% |
| Exact-context rate | 95.83% | 50.00% | 83.33% | 60.42% |
| Hallucinated-field rate | 0.00% | 0.00% | 0.00% | 0.00% |
| Valid-JSON rate | — (không gọi AI) | 100.00% | — | — |
| Schema-valid rate | — | 100.00% | — | — |
| Fallback rate | — | — | 43.75% | 0.00% |
| Lỗi chưa bắt (HTTP 500 nếu ở production) | 0 | — | 0 | 0 |

Lượt lỗi phía AI (cột B): không có. JSON chứa khoá cấm (`lat`, `restaurantId`, …) ở 0 lượt; giá trị ngoài whitelist bị loại ở 0 lượt.

## 3. Latency: offline tách riêng với AI thật

| Loại | Mean | P95 | Ghi chú |
| :--- | :---: | :---: | :--- |
| Offline baseline đã lưu (rule/fake) | 0.565 ms | 0.629 ms | Đo trong `evaluation_results.json`, không có mạng |
| Offline đo lại lần này (rule/fake) | 1.731 ms | 2.400 ms | Cùng máy chạy live |
| **Faculty AI thật: một lượt gọi API (thành công)** | **8,549.2 ms** | **13,507.4 ms** | max 15,536.5 ms; trung bình 887.3 prompt token / 171.1 completion token |
| Faculty AI thật: mọi lượt gọi | 8,549.2 ms | 13,507.4 ms | Gồm cả lượt lỗi |
| Đầu-cuối C (prod, timeout 8 s) | 7,540.4 ms | 8,001.1 ms | AI bị cắt ở 8 s, cộng thời gian guardrail/fallback cục bộ |
| Đầu-cuối C′ (không timeout) | 8,550.0 ms | 13,507.9 ms | |

**21/48** lượt gọi AI vượt timeout production 8 s.

## 4. Hai lỗi cũ D16 và R16

| ID | Câu | A. Rule/Fake | B. AI thô + schema | C. Cuối (prod) |
| :--- | :--- | :--- | :--- | :--- |
| `D16` | Kiếm chỗ ăn phá lấu bò bánh mì gần trường buổi xế chiều tầm 45 cành | ❌ query(exp=pha lau bo, pred=banh mi); perPersonBudget(exp=45000, pred=None) | ❌ query(exp=pha lau bo, pred=pha lau bo banh mi) | ❌ query(exp=pha lau bo, pred=pha lau bo banh mi) |
| `R16` | Mới lĩnh lương muốn tự thưởng bữa tối sang chảnh một chút ở trung tâm | ❌ mode(exp=recommendation, pred=None); occasion(exp=gap-go-lich-su, pred=None) | ❌ areaPreference(exp=all, pred=Quận 1) | ❌ areaPreference(exp=all, pred=Quận 1) |

## 5. Lỗi mới của live model (sai ở B hoặc C nhưng đúng ở baseline)

| ID | Câu | A. Rule/Fake | B. AI thô + schema | C. Cuối (prod) |
| :--- | :--- | :--- | :--- | :--- |
| `A02` | Có thể ăn phở bò hoặc gợi ý món khác quanh Quận 3 cũng được | ✅ khớp | ❌ query(exp=pho bo, pred=None) | ✅ khớp |
| `A03` | Không ăn cay, không ăn bún bò nhé | ✅ khớp | ❌ negatedTerms(exp=['bun bo', 'cay'], pred=['bun bo']) | ✅ khớp |
| `A04` | Tối nay đi 4 người ở Quận 1 khoảng 120k mỗi người | ✅ khớp | ❌ mode(exp=None, pred=recommendation) | ✅ khớp |
| `A06` | Chưa chốt ăn mì Quảng hay gợi ý món gì khác cho trưa nay | ✅ khớp | ❌ query(exp=mi quang, pred=None) | ✅ khớp |
| `A07` | Đói bụng quá tìm chỗ ngồi gần đây đi | ✅ khớp | ❌ mode(exp=None, pred=recommendation); radiusKm(exp=2.0, pred=None) | ✅ khớp |
| `A08` | Tránh đồ dầu mỡ và hải sản ra nhé, đi 2 người | ✅ khớp | ❌ negatedTerms(exp=['dau mo', 'hai san'], pred=['hai san']) | ✅ khớp |
| `A09` | Ăn cơm gà hay bún chả buổi trưa quanh Quận 1 tầm 70k | ✅ khớp | ❌ mode(exp=None, pred=recommendation) | ✅ khớp |
| `A10` | Ngân sách tổng 300k cho 3 người vào buổi trưa | ✅ khớp | ❌ mode(exp=None, pred=recommendation) | ❌ mode(exp=None, pred=recommendation) |
| `A11` | Bánh canh hoặc món gì khác nhẹ nhàng cũng được ở Quận 5 | ✅ khớp | ❌ mode(exp=None, pred=recommendation); query(exp=banh canh, pred=None) | ✅ khớp |
| `A12` | Không thích phở tái và đồ cay, tối nay ở Quận 3 | ✅ khớp | ❌ negatedTerms(exp=['cay', 'pho tai'], pred=['pho tai']) | ✅ khớp |
| `A13` | Gợi ý thử cơm tấm thanh đạm hoặc xem quán khác quanh Quận 1 | ✅ khớp | ❌ mode(exp=None, pred=recommendation) | ✅ khớp |
| `A14` | Cần chỗ ăn cho cặp đôi dưới 100k mỗi người ở trung tâm | ✅ khớp | ❌ mode(exp=None, pred=recommendation); areaPreference(exp=all, pred=Quận 1) | ❌ mode(exp=None, pred=recommendation); areaPreference(exp=all, pred=Quận 1) |
| `A15` | Lẩu Thái hay pizza tối nay cho nhóm 4 người | ✅ khớp | ❌ mode(exp=None, pred=recommendation) | ✅ khớp |
| `D03` | Sáng nay tìm quán phở tái gần đây một mình dưới 60 nghìn | ✅ khớp | ❌ radiusKm(exp=2.0, pred=None) | ❌ radiusKm(exp=2.0, pred=None) |
| `D07` | Tìm quán bún bò ở Bình Thạnh không ăn cay tầm 70k/người | ✅ khớp | ❌ negatedTerms(exp=['cay'], pred=[]) | ✅ khớp |
| `D09` | Tim quan pho bo quanh trung tam ban kinh 5km | ✅ khớp | ❌ areaPreference(exp=all, pred=None) | ❌ areaPreference(exp=all, pred=None) |
| `R03` | Gợi ý quán món chay không gian yên tĩnh lịch sự ở Quận 1 dưới 120k/người cho 2 người | ✅ khớp | ❌ flavors(exp=['co-mon-chay', 'khong-gian-yen-tinh'], pred=['khong-gian-yen-tinh']) | ❌ flavors(exp=['co-mon-chay', 'khong-gian-yen-tinh'], pred=['khong-gian-yen-tinh']) |
| `R06` | Hôm nay ngán bún bò và không ăn cay, tư vấn món cơm Việt ít dầu mỡ buổi trưa dưới 75k | ✅ khớp | ❌ negatedTerms(exp=['bun bo', 'cay'], pred=['bun bo']) | ✅ khớp |
| `R09` | Giờ nghỉ trưa văn phòng cần ăn nhanh gọn nhẹ bụng ở Quận 3 bán kính 2km | ✅ khớp | ❌ flavors(exp=['thanh-dam'], pred=['it-dau-mo']) | ✅ khớp |
| `R11` | Đề xuất chỗ ăn vặt nhẹ nhàng ít béo cho 2 đứa chiều tối ở Quận 3 tầm 60k/người | ✅ khớp | ❌ flavors(exp=['it-dau-mo', 'thanh-dam'], pred=['it-dau-mo', 'khong-gian-yen-tinh']) | ✅ khớp |
| `R12` | Đừng gợi ý lẩu hay đồ nướng nhé, muốn tìm món nước thanh đạm buổi tối ở Quận 1 | ✅ khớp | ❌ mode(exp=recommendation, pred=direct); query(exp=None, pred=mon nuoc) | ✅ khớp |
| `R13` | Tùy hệ thống gợi ý cho buổi trưa 2 người ở trung tâm từ 4 sao | ✅ khớp | ❌ areaPreference(exp=all, pred=Quận 1) | ❌ areaPreference(exp=all, pred=Quận 1) |

Lượt gọi lỗi:
- Không có lượt gọi lỗi.

Lỗi chưa được bắt trong đường production (không timeout):
- Không có.

## 5b. Phân tích lỗi của live model (đọc tay từng output, lần chạy 2026-12-11 07:58–08:05 UTC)

**Hai lỗi cũ.** Model thật sửa được phần chính của cả hai lỗi cũ, nhưng vẫn lệch quy ước nhãn:

- `D16` (*"…phá lấu bò bánh mì… tầm 45 cành"*): model hiểu đúng tiếng lóng `45 cành → 45000/người`, điều mà rule parser không làm được. Model gộp `query = "phá lấu bò bánh mì"` (món phá lấu ăn kèm bánh mì) trong khi nhãn chỉ lấy `phá lấu bò`. Cách hiểu này hợp lý về ngôn ngữ, nhưng chưa khớp nhãn. Model còn suy `time = lunch` cho "xế chiều"; trường này không có trong nhãn nên không bị chấm.
- `R16` (*"…bữa tối sang chảnh… ở trung tâm"*): model sửa đúng `mode = recommendation`, `occasion = gap-go-lich-su`, `time = dinner`, là các trường rule parser bỏ sót. Lỗi còn lại duy nhất là `areaPreference`: model hiểu "trung tâm" là `Quận 1`, còn nhãn quy ước là `all`.

**Lỗi mới, nhóm theo nguyên nhân (cột B, AI thô):**

| Nhóm lỗi | Câu | Nhận xét |
| :--- | :--- | :--- |
| Câu mơ hồ bị đoán thành `recommendation` thay vì `mode = null` | A04, A07, A09, A10, A11, A13, A14, A15 (8/16 câu ambiguous) | Đây là lỗi nặng nhất. Model không theo quy tắc "phân vân 2 món / chỉ nêu điều kiện → hỏi lại" trong prompt. Vẫn có 8/16 câu ambiguous mà model sinh `clarificationQuestions`. |
| Câu mơ hồ có món: bỏ mất `query` | A02, A06, A11 | Nhãn giữ món người dùng nhắc (`phở bò`, `mì Quảng`, `bánh canh`) dù `mode = null`. Model để `query = null`. |
| Phủ định không phải tên món bị bỏ sót (`cay`, `dầu mỡ`) | A03, A08, A12, D07, R06 | Model chỉ đưa tên món vào `negatedTerms`. Guardrail production gộp `negatedTerms` từ rule parser nên cột C sửa được hết nhóm này. |
| "trung tâm" → `Quận 1` thay vì `all` | R13, A14 (và R16) | Đây là quy ước nhãn chưa được ghi trong prompt. Cách hiểu của model không vô lý. |
| "gần đây" không suy ra `radiusKm = 2` | D03, A07 | Quy ước mặc định 2 km chỉ có trong rule parser, prompt không nhắc. |
| Không dấu "trung tam" → không nhận ra khu vực | D09 | Model giữ `query = "pho bo"` đúng nhưng bỏ trống `areaPreference`. |
| Chọn sai/thiếu `flavors` | R03 (thiếu `co-mon-chay`), R09, R11 | Ranh giới `thanh-dam` / `it-dau-mo` / `khong-gian-yen-tinh` chưa rõ. |
| Lấy nhóm món làm `query` | R12 (`query = "món nước"`, `mode = direct`) | Model hiểu "muốn tìm món nước" là món cụ thể. |

**Vì sao cột C (prod) trông tốt hơn C′?** 21/48 lượt bị cắt ở timeout 8 s, trong đó **14/16 câu ambiguous** (output dài hơn vì có câu hỏi làm rõ) và 7 câu recommendation. Các lượt này rơi về rule parser, vốn được viết cùng với nhãn. Vì vậy mode accuracy 87.5% của nhóm ambiguous ở cột C **chủ yếu là công của rule parser, không phải của AI**. Khi bảo vệ, không nên dùng cột C làm bằng chứng cho chất lượng AI.

**Không có hallucination.** Không lượt nào sinh `lat`/`lng`/`restaurantId`/giá quán/`consent`, không đánh dấu cold-start sai, và không để món bị phủ định lọt vào `query`. JSON hợp lệ 48/48 và qua schema 48/48.

**Hướng cải thiện (không thực hiện trong lần đo này để giữ prompt cố định):** ghi rõ trong prompt các quy ước nhãn (`trung tâm → all`, `gần đây → 2 km`, phủ định cả vị/thành phần, giữ `query` khi `mode = null`), thêm ví dụ few-shot cho câu mơ hồ, rồi đo lại `final01-parse-v2` trên một bộ câu **mới** để tránh overfit vào 48 câu này.

## 6. Chênh lệch so với offline baseline

| Metric | A → B | A → C (prod) |
| :--- | :---: | :---: |
| Mode accuracy | -16.67 điểm % | -2.09 điểm % |
| Field F1 | -5.78 điểm % | -1.88 điểm % |
| Exact-context | -45.83 điểm % | -12.50 điểm % |
| Hallucinated-field | +0.00 điểm % | +0.00 điểm % |

## 7. Giới hạn

1. Nhãn của 48 câu được viết cùng lúc với rule parser, nên baseline rule/fake có lợi thế "học đúng đề". AI không được tune theo bộ này: prompt giữ nguyên `final01-parse-v1`.
2. Mỗi câu chỉ gọi 1 lần với `temperature=0`. Chưa đo độ dao động giữa nhiều lần chạy hay theo giờ cao điểm của server khoa.
3. Latency phụ thuộc tải của server `api-fit.hcmus.edu.vn` lúc chạy (2026-12-11T07:58:06.778545+00:00 → 2026-12-11T08:04:46.090682+00:00 UTC) và đường mạng từ máy chạy.
4. Hallucinated-field rate dùng đúng định nghĩa của baseline (khoá cấm, cold-start không có căn cứ, món phủ định lọt vào `query`). Giá trị ngoài whitelist được báo riêng ở mục 2.
5. Cột C mô phỏng timeout production bằng latency thật đã đo, thay vì gọi lại API với timeout 8 s. Mỗi câu vẫn chỉ tốn đúng 1 lượt gọi.

## 8. Kết luận có thể bảo vệ khi vấn đáp

- AI thô (`Qwen-27B`) đạt exact-context 50.00% và field F1 93.15%, so với rule/fake 95.83% / 98.93%. AI thô **chưa vượt** baseline rule trên bộ này, nên không thể nói LLM "tốt hơn".
- Với timeout production 8 s, fallback rate là 43.75%. Kết quả cuối có exact-context 83.33% và hallucinated-field 0.00%. Nhờ guardrail và fallback, hệ thống vẫn trả về bản nháp hợp lệ để người dùng xác nhận.
- Một lượt gọi AI mất trung bình 8,549.2 ms (P95 13,507.4 ms). Con số này lớn hơn rule parser (< 1 ms) khoảng 4 bậc độ lớn, nên latency offline 1–2 ms không đại diện cho trải nghiệm khi bật AI.
- Đề xuất: giữ rule parser làm đường mặc định hoặc fallback. Chỉ bật AI khi đã chỉnh timeout và UI chờ phù hợp, và không dùng kết quả fake làm bằng chứng cho chất lượng AI.

## 9. File đi kèm

- `raw_runs.jsonl`: mỗi dòng là 1 lượt gọi live (input, expected, nội dung model trả về, usage, latency, lỗi). Đã xoá secret và không lưu header.
- `summary.json`: toàn bộ metric + chấm điểm từng câu cho cả 4 cột.
- Tái lập: `cd backend && python -m app.features.request_parser.evaluation.live_faculty_eval --report-only`. Lệnh này tính lại từ `raw_runs.jsonl` và không gọi API.
