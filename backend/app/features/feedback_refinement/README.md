# Feedback and Refinement (FINAL-06)

This feature separates two operations:

- `POST /api/v1/recommendations/refine`: applies an explicit user constraint only to the current decision session, creates a child `decision_run`, and reruns the same recommendation pipeline and hard filters.
- `POST /api/v1/feedback`: stores a menu, price, location, or review-warning correction as `pending`. It never edits shared restaurant data before verification.

`decision_runs.parent_decision_run_id` and `iteration` preserve lineage. Excluded restaurants and applied feedback are cumulative across refinements. The service does not invent a new radius, budget, dish, or flavor: numeric/text changes must be supplied through `contextPatch`; otherwise “too far/expensive” only excludes the selected restaurant.

## Sample requests

Session refinement:

```json
{
  "parentDecisionRunId": "decision-abc123",
  "feedback": {
    "kind": "session_refinement",
    "actorType": "user",
    "targetType": "restaurant",
    "targetId": "quan-goc-hue",
    "feedbackType": "too_far",
    "description": "Tôi muốn xem quán khác gần hơn"
  },
  "contextPatch": {},
  "excludedRestaurantIds": []
}
```

The response contains a new `decisionRunId`, `parentDecisionRunId`, `iteration`, the validated `searchContext`, reranked `items`, and `changeSummary`.

```json
{
  "decisionRunId": "decision-def456",
  "parentDecisionRunId": "decision-abc123",
  "iteration": 2,
  "appliedFeedback": ["too_far"],
  "excludedRestaurantIds": ["quan-goc-hue"],
  "searchContext": {"mode": "recommendation"},
  "items": [],
  "changeSummary": {
    "previousTopRestaurantId": "quan-goc-hue",
    "newTopRestaurantId": "com-tam-pho",
    "addedRestaurantIds": [],
    "removedRestaurantIds": ["quan-goc-hue"],
    "rankChanges": []
  },
  "feedbackReceipt": {
    "id": "feedback-xyz789",
    "kind": "session_refinement",
    "status": "accepted"
  }
}
```

The shortened `searchContext`, `items`, and receipt above illustrate the response shape; the real API returns the complete validated contracts.

Data correction:

```json
{
  "decisionRunId": "decision-abc123",
  "feedback": {
    "kind": "data_correction",
    "actorType": "user",
    "targetType": "restaurant",
    "targetId": "quan-goc-hue",
    "feedbackType": "incorrect_price",
    "description": "Giá tại quán khác với giá đang hiển thị",
    "evidencePath": null
  }
}
```

The response status is `pending` and explicitly states that shared data has not changed.

```json
{
  "id": "feedback-xyz789",
  "decisionRunId": "decision-abc123",
  "kind": "data_correction",
  "status": "pending",
  "message": "Đã ghi nhận phản hồi ở trạng thái chờ xác minh. Dữ liệu dùng chung chưa bị thay đổi.",
  "submittedAt": "2026-11-26T10:00:00Z",
  "appliedDecisionRunId": null
}
```
