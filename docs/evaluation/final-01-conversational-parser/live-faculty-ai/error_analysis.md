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
