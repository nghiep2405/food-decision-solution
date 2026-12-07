# FINAL-04 — Review Overview và đánh giá Review Reliability

- **Owner:** Nguyễn Thiên Vũ (`25127557`)
- **Reviewer:** Nguyễn Trọng Trực
- **Feature commit:** `1366f82` — `FINAL-04 Review overview và đánh giá Review Reliability`
- **Integration commit:** `38b2a06` — `FINAL-04 integrate review reliability overview`
- **Result provenance:** chạy lại trên local `main` tại `55a1c03`; dataset và evaluation script giữ nguyên từ branch owner. `main` có một điều chỉnh nhỏ cho phạm vi phủ định trong sentiment classifier.
- **Dataset:** 84 review synthetic thuộc 12 quán, tách theo quán thành 42 dev và 42 holdout test.
- **Cấu hình:** similarity threshold `0.85`; burst window `10` phút; burst minimum `3`; Isolation Forest bật.

## 1. Sentiment benchmark

| Split | N | Accuracy | Macro precision | Macro recall | Macro-F1 | Errors |
|---|---:|---:|---:|---:|---:|---:|
| Dev | 42 | 0.9286 | 0.9286 | 0.9583 | 0.9378 | 3 |
| Holdout test | 42 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 |

Test confusion matrix (`actual × predicted`, thứ tự positive/negative/neutral):

| Actual | Positive | Negative | Neutral |
|---|---:|---:|---:|
| Positive | 23 | 0 | 0 |
| Negative | 0 | 8 | 0 |
| Neutral | 0 | 0 | 11 |

Kết quả hoàn hảo trên test chỉ áp dụng cho dataset synthetic hiện tại; không được xem là 100% chính xác trên review thực tế.

## 2. Reliability signal benchmark — holdout test

| Signal | Precision | Recall | F1 | FPR | TP | FP | FN |
|---|---:|---:|---:|---:|---:|---:|---:|
| `duplicateContent` | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 2 | 0 | 0 |
| `textRatingConflict` | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 2 | 0 | 0 |
| `postingBurst` | 0.2727 | 1.0000 | 0.4286 | 0.2051 | 3 | 8 | 0 |
| `extremeRating` | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 4 | 0 | 0 |
| `metadataOutlier` | 0.1429 | 1.0000 | 0.2500 | 0.1463 | 1 | 6 | 0 |

## 3. So sánh phương pháp — phát hiện review có ít nhất một signal

| Method | Precision | Recall | F1 | FPR | TP | FP | FN |
|---|---:|---:|---:|---:|---:|---:|---:|
| Text Similarity | 1.0000 | 0.2222 | 0.3636 | 0.0000 | 2 | 0 | 7 |
| Metadata Anomaly | 0.3810 | 0.8889 | 0.5333 | 0.3939 | 8 | 13 | 1 |
| Combined | 0.4091 | 1.0000 | 0.5806 | 0.3939 | 9 | 13 | 0 |

Combined đạt recall cao nhất và không bỏ sót review suspicious đã gắn nhãn, nhưng tạo nhiều false positive. Trong phân tích theo từng flag có 14 review nhận thêm signal ngoài gold label; chủ yếu đến từ `postingBurst` và `metadataOutlier`. Vì vậy UI chỉ nên diễn đạt đây là tín hiệu cần chú ý, không kết luận review giả, seeding hoặc phá quán.

## 4. Evidence còn thiếu

- CSV có 32 dòng dự kiến làm IAA overlap nhưng chưa có `annotator_2_sentiment`; chưa tính được raw agreement hoặc Cohen's Kappa.
- Dataset là synthetic benchmark, chưa đại diện đầy đủ review thực tế.
- Threshold chỉ nên tinh chỉnh trên dev; kết quả test phải giữ làm holdout evidence.

## 5. Artifact và cách chạy lại

- [Dev raw result](evaluation_results_dev.json)
- [Holdout test raw result](evaluation_results_test.json)
- Dataset: `backend/app/features/review_reliability/evaluation/review_eval_dataset.json`
- Annotation guideline: `backend/app/features/review_reliability/evaluation/annotation_guideline.md`

Chạy từ thư mục `backend`:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m app.features.review_reliability.evaluation.evaluate --split dev --output "..\docs\evaluation\final-04-review-reliability\evaluation_results_dev.json"
.\.venv\Scripts\python.exe -X utf8 -m app.features.review_reliability.evaluation.evaluate --split test --output "..\docs\evaluation\final-04-review-reliability\evaluation_results_test.json"
```

