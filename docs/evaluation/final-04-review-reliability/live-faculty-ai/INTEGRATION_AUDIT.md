# Integration audit — Review Reliability live explanation

## Trạng thái artifact ngày 12/12/2026

Artifact `runs_20261212_214519.json` được giữ nguyên để truy vết nhưng chưa nên
dùng làm benchmark Faculty AI cuối cùng:

- 16/24 trường hợp dùng fallback;
- các trường hợp fallback có latency khoảng 1–2 ms, cho thấy không có live call;
- một trường hợp mất khoảng 10 giây, phù hợp với timeout/kết nối sai endpoint;
- `valid JSON = 24/24` bao gồm JSON do fallback cục bộ sinh ra, không đồng nghĩa
  với 24 response hợp lệ từ Faculty AI.

## Nguyên nhân tích hợp

Branch ban đầu chỉ đọc `LLM_API_KEY` và `COLAB_API_URL`, gửi payload tùy chỉnh
`{prompt, temperature, max_tokens}` và chờ field `output`. API Khoa của dự án là
OpenAI-compatible, dùng `AI_*`/`FACULTY_*`, endpoint `/chat/completions`, field
`messages` và response `choices[0].message.content`.

## Trạng thái sau tích hợp

Production provider hiện:

1. ưu tiên `AI_API_BASE_URL/AI_API_KEY/AI_TEXT_MODEL`;
2. chấp nhận alias `FACULTY_API_*` và `FACULTY_AI_*`;
3. gọi đúng `/chat/completions` và yêu cầu JSON object;
4. kiểm tra schema/từ cấm rồi mới trả explanation;
5. fallback an toàn khi thiếu key, timeout hoặc output không hợp lệ;
6. vẫn hỗ trợ `COLAB_API_URL/LLM_API_KEY` như adapter legacy.

Contract đã được kiểm thử bằng `httpx.MockTransport`, không dùng key hoặc quota
thật trong quá trình merge.

## Cách chạy lại live benchmark

Trong `backend/.env` hoặc environment:

```text
USE_FAKE_AGENT=false
AI_API_BASE_URL=https://api-fit.hcmus.edu.vn/v1
AI_API_KEY=<không commit>
AI_TEXT_MODEL=Qwen-27B
```

Sau đó chạy từ `backend`:

```powershell
.\.venv\Scripts\python.exe -m app.features.review_reliability.evaluation.evaluate_live_explanation --limit 3
```

Chỉ chạy đủ 24 case sau khi smoke test xác nhận `usedFallback=false`. Kết quả
mới phải lưu với timestamp mới; không ghi đè artifact cũ.
