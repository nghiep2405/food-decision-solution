# Báo cáo Hiệu chỉnh và Đánh giá Trọng số Recommendation (`FINAL-05`)

- **Owner:** Nguyễn Trọng Trực (`25127535`)
- **Reviewer:** Nguyễn Thiên Vũ
- **Dataset:** `backend/app/features/recommendation/evaluation/benchmark_contexts_36.json` (**36 `SearchContext`**: 18 `direct` + 18 `recommendation` trên tập ứng viên 18 nhà hàng)
- **Phân tách dữ liệu:** **24 contexts `dev`** (dùng cho Grid Search) và **12 contexts `holdout test`** (chỉ đo 1 lần để chốt kết luận)
- **Prompt Version:** `final05-rec-v2`
- **Chiến lược trọng số được chọn:** `mode_adaptive_v1` (`direct_v1` + `recommendation_v1` kết hợp Hybrid Guardrailed Agent)

---

## 1. Cấu hình Trọng số Rút ra từ Grid Search trên Tập `Dev`

| Profile (`weightVersion`) | `dishRelevance` / `preferenceMatch` | `distance` | `rating` | `priceFit` | `menuConfidence` | `reviewReliability` | `agentBlendAlpha` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `equal_v1` | `0.1667` | `0.1667` | `0.1667` | `0.1667` | `0.1667` | `0.1665` | `0.00` |
| `mvp_handcrafted_v1` | `0.2800` | `0.2200` | `0.1800` | `0.1600` | `0.0800` | `0.0800` | `0.40` |
| `tuned_shared_dev_v1` | `0.3800` | `0.1400` | `0.1200` | `0.1400` | `0.1000` | `0.1200` | `0.25` |
| **`direct_v1` (Tuned Direct)** | **`0.2400`** | **`0.1400`** | **`0.1200`** | **`0.2000`** | **`0.1000`** | **`0.2000`** | **`0.25`** |
| **`recommendation_v1` (Tuned Rec)** | **`0.3800`** | **`0.1400`** | **`0.1200`** | **`0.1400`** | **`0.1000`** | **`0.1200`** | **`0.25`** |

---

## 2. Kết quả trên Tập `Holdout Test` (12 Contexts: 6 `Direct` + 6 `Recommendation`)

| Cấu hình so sánh | Direct `nDCG@5` | Rec `nDCG@5` | Overall `nDCG@5` | `Precision@3` | `MRR` | Hard Violation | Missing-Signal Err | Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Equal Weights (Deterministic)** | `0.9911` | `0.9216` | **`0.9564`** | `0.7222` | `1.0000` | `0.0%` | `0.0%` | `1.57 ms` |
| **2. MVP Handcrafted Shared (Deterministic)** | `0.9844` | `0.9177` | **`0.9511`** | `0.7222` | `1.0000` | `0.0%` | `0.0%` | `1.59 ms` |
| **3. Tuned Shared Profile (Deterministic)** | `0.9844` | `0.9219` | **`0.9531`** | `0.7500` | `1.0000` | `0.0%` | `0.0%` | `1.58 ms` |
| **4. Tuned Mode-Adaptive (Deterministic)** | `0.9911` | `0.9219` | **`0.9565`** | `0.7500` | `1.0000` | `0.0%` | `0.0%` | `1.56 ms` |
| **5. Agent-Only (Post-Guardrail)** | `0.9653` | `0.9106` | **`0.9380`** | `0.7222` | `1.0000` | `0.0%` | `0.0%` | `1.92 ms` |
| **6. Hybrid Mode-Adaptive + Agent (Selected)** | `0.9911` | `0.9219` | **`0.9565`** | `0.7500` | `1.0000` | `0.0%` | `0.0%` | `1.97 ms` |

---

## 3. Kết quả trên Tập `Train / Dev` (24 Contexts: 12 `Direct` + 12 `Recommendation`)

| Cấu hình so sánh | Direct `nDCG@5` | Rec `nDCG@5` | Overall `nDCG@5` | `Precision@3` | `MRR` | Hard Violation | Missing-Signal Err | Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Equal Weights (Deterministic)** | `0.9806` | `0.9082` | **`0.9444`** | `0.7569` | `1.0000` | `0.0%` | `0.0%` | `1.61 ms` |
| **2. MVP Handcrafted Shared (Deterministic)** | `0.9806` | `0.9260` | **`0.9533`** | `0.7569` | `1.0000` | `0.0%` | `0.0%` | `1.59 ms` |
| **3. Tuned Shared Profile (Deterministic)** | `0.9842` | `0.9356` | **`0.9599`** | `0.7708` | `1.0000` | `0.0%` | `0.0%` | `1.57 ms` |
| **4. Tuned Mode-Adaptive (Deterministic)** | `0.9842` | `0.9356` | **`0.9599`** | `0.7708` | `1.0000` | `0.0%` | `0.0%` | `1.58 ms` |
| **5. Agent-Only (Post-Guardrail)** | `0.9704` | `0.8822` | **`0.9263`** | `0.7292` | `1.0000` | `0.0%` | `0.0%` | `1.92 ms` |
| **6. Hybrid Mode-Adaptive + Agent (Selected)** | `0.9842` | `0.9251` | **`0.9546`** | `0.7569` | `1.0000` | `0.0%` | `0.0%` | `1.89 ms` |

---

## 4. Phân tích & Lý do Chọn `mode_adaptive_v1` (`direct_v1` + `recommendation_v1`)

1. **Giải quyết triệt để Double-Counting (`P0-05`):** Ở chế độ `direct`, việc thay tín hiệu nhị phân bằng `dishRelevance` (phân tầng giữa món `verified` khớp chính xác, biến thể, menu `outdated` và quán giữ theo tag) giúp các quán như `quan-goc-hue` và `eval-mi-quang-hoi-pho` luôn xếp trên các quán menu cũ/thiếu giá (`bun-bo-ba-nam`, `mi-quang-song-thu`).
2. **Tại sao `Agent-Only` kém hơn cấu hình Deterministic/Hybrid đã hiệu chỉnh?** Mô hình Agent thuần có xu hướng thiên vị điểm `rating` cao (`4.9★`) như `eval-bun-bo-co-lan` hoặc `bep-nha-an` (`4.8★`) dù các quán này ở xa hơn, giá sát trần hoặc có cảnh báo cụm đánh giá trùng lặp (`reviewReliability = medium`). Khi kết hợp **75% Tuned Mode-Adaptive Deterministic + 25% Guardrailed Agent** (`Hybrid`), hệ thống giữ vững kỷ luật về khoảng cách, giá cả và độ tin cậy review.
3. **So sánh Shared Profile vs. Mode-Adaptive (`P1-01`):** *Direct Search* nhạy cảm mạnh hơn với khoảng cách di chuyển, sự phù hợp giá món cụ thể và độ xác minh thực đơn, trong khi *Personalized Recommendation* cần trọng số cao hơn cho `preferenceMatch` (`cuisines`, `flavors`, `occasion`). Tách `direct_v1` và `recommendation_v1` dưới chiến lược `mode_adaptive_v1` cho `nDCG@5` cao nhất hoặc ngang bằng tốt nhất ở cả hai mode mà **tỷ lệ vi phạm ràng buộc cứng = `0.0%`** và **tỷ lệ lỗi tín hiệu thiếu = `0.0%`**.
4. **Giới hạn trung thực:** Tập đánh giá gồm 36 ngữ cảnh trên 18 nhà hàng đối chứng tại TP.HCM dùng `FakeRecommendationAgent` để đảm bảo tính tái lập 100% offline. Khi chạy với LLM thật qua mạng, độ trễ sẽ tăng lên mức vài trăm ms nhưng vẫn luôn được bảo vệ bởi bộ kiểm tra chống hallucination và cơ chế `deterministic-fallback-v2`.
