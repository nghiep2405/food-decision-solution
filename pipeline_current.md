# Current System Pipeline

## 1. Current end-to-end flow

```mermaid
flowchart TD
    Home[Home: choose direct search or recommendation]
    Direct[Direct search: dish, map area and filters]
    Recommend[Recommendation: preferences, location, budget and consent]
    Discovery[Find restaurant candidates]
    Rank[Hard filters, agent ranking or deterministic fallback]
    Results[Ranked results with reasons and missing-data warnings]
    Detail[Restaurant detail and normalized menu]
    Budget[Select dishes and calculate budget]
    Review[Analyze review reliability]

    Home --> Direct --> Discovery --> Results
    Home --> Recommend --> Rank --> Results
    Results --> Detail
    Detail --> Budget
    Detail --> Review
    Budget --> Detail
    Review --> Detail
```

The two entry modes share the same result, restaurant-detail, menu, budget and review screens. Missing prices, menu evidence, routes or review evidence remain unknown/unverified and are not replaced with invented values.

## 2. Runtime behavior

### Direct search

1. The user enters a mandatory dish or dish category (or uses the quick natural-language bar via `POST /api/v1/requests/parse` to pre-fill draft fields), optional maximum budget, and map area (radius `0.2–20 km` or visible bounding box). Direct Search never auto-submits an empty query on page load; users without a dish in mind can switch directly to Recommendation.
2. The UI maps the confirmed request to the shared `SearchContext` (`mode="direct"`, non-empty `query`) and calls `POST /api/v1/recommendations/detailed`, the same backend pipeline used by Recommendation.
3. The backend calculates distances, applies mandatory dish and area/budget hard filters, and scores surviving candidates using `dishRelevance` (avoiding binary double-counting) under `weightVersion="direct_v1"`. Candidates with missing data remain visible as pending/unverified with explicit warnings, preserving `decisionRunId`, score, and explanation.
4. Selecting a restaurant opens its detail and menu flow.

`GET /api/v1/restaurants/search` belongs to the first demo, is marked deprecated in OpenAPI and is not used by the current frontend. New discovery, provider and filtering rules must be implemented only in the shared recommendation pipeline.

### Recommendation

1. The user can type a natural-language Vietnamese request (or pick one of 4 suggestion chips) parsed via `POST /api/v1/requests/parse`, review/edit extracted chips, answer clarification questions if the mode is ambiguous, or explicitly confirm Cold-start ("chưa có ưu tiên"). Consent checkboxes remain explicit and are never auto-checked by the parser.
2. Once confirmed, the UI converts the state to the shared `SearchContext` contract (`mode="recommendation"`) and calls `POST /api/v1/recommendations/detailed`.
3. The backend loads candidates from SQLite (or configured `candidateSource`), calculates current distance, applies reliable hard filters, and scores `preferenceMatch` + context signals under `weightVersion="recommendation_v1"` (`promptVersion="final05-rec-v2"`).
4. The recommendation agent may rank only the supplied candidate IDs. Invalid or invented IDs and false signal claims are rejected.
5. If the AI API is missing or fails, deterministic ranking returns a valid result instead of breaking the flow, logging `mode`, `weightVersion`, `modelVersion`, and `promptVersion` in `decision_runs`.
6. Results preserve the backend ranking and show its reasons, used signals, missing signals and data warnings.

Local-first is the default and reproducible source. Live external discovery is opt-in with `ENABLE_EXTERNAL_PLACES=true` and `EXTERNAL_PLACES_API_URL`; otherwise the comparison uses deterministic external sample candidates.

### Menu, OCR and budget

1. Opening a restaurant requests `GET /api/v1/restaurants/{restaurantId}/menu`.
2. A stored normalized menu replaces the UI demo menu. If no menu is available, the UI keeps demo data and shows a warning rather than failing silently.
3. Dish variants and quantities are passed to the Budget screen to calculate total, per-person cost and budget difference.
4. `POST /api/v1/menus/ocr` accepts a menu image and supports `visual` or `textPipeline` processing.
5. OCR stores the source asset, run metadata, raw output and a new normalized menu version without overwriting previous runs.

OCR upload is available in the backend contract but does not yet have an upload control in the main UI. Real OCR requires the Faculty AI environment variables; the text pipeline also requires the Tesseract executable with Vietnamese and English language data.

### Review reliability

1. The Review Reliability screen calls `POST /api/v1/reviews/analyze` with the selected restaurant and method.
2. `textSimilarity` uses TF-IDF and cosine similarity; `metadataAnomaly` uses Isolation Forest; `combined` runs both.
3. The agent summarizes only detected signals. Without an agent service, the backend uses a safe local explanation.
4. Too little evidence returns `insufficient_evidence`; other results use cautious `normal` or `potentially_suspicious` wording.
5. The UI shows loading, result and provider-error states and supports retry.

### Feedback and refinement

1. Direct Search and Recommendation both retain the `decisionRunId` returned by the shared recommendation pipeline.
2. From the result list or a restaurant card, the user can open `#/feedback` and choose session refinement or data correction.
3. Session refinement creates a validated context patch, preserves hard filters, reruns the same pipeline and stores a child decision run with `parentDecisionRunId` and `iteration`.
4. “Too far”, “too expensive”, or “exclude restaurant” removes the selected restaurant for the current session. A radius, budget, dish, or flavor changes only when the user supplies the new value.
5. Menu, price, location and review-warning corrections are stored as `pending`; restaurant/menu/review records are not changed before verification.
6. The UI displays the applied iteration and top-result changes and can restore the previous local result snapshot.

## 3. Active API endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/restaurants/search` | Deprecated compatibility endpoint for the first demo; do not add new business rules. |
| `POST /api/v1/requests/parse` | Parse natural-language Vietnamese requests into `ParsedRequestDraft` with decision-table mode classification and clarification questions. |
| `POST /api/v1/recommendations` | Return the canonical ranked result. |
| `POST /api/v1/recommendations/detailed` | Return ranking plus execution/fallback metadata. |
| `GET /api/v1/recommendations/comparison` | Compare local-first and external-first strategies. |
| `GET /api/v1/restaurants/{restaurantId}/menu` | Load the active normalized menu. |
| `POST /api/v1/menus/ocr` | Process and store a menu image. |
| `POST /api/v1/reviews/analyze` | Run one or both review-reliability methods. |
| `POST /api/v1/feedback` | Store a data correction as pending for verification. |
| `POST /api/v1/recommendations/refine` | Apply session feedback and create a linked reranked decision run. |

The frontend uses `VITE_API_BASE_URL` when provided and otherwise connects to `http://127.0.0.1:8000`. CORS allows the frontend development origins and the `GET`, `POST` and `OPTIONS` methods.

## 4. Use-case coverage

| Use case | Current status |
|---|---|
| UC-01 Define request and search area | Implemented in both entry modes. |
| UC-02 Discover candidates | Direct Search and Recommendation both use the shared SQLite/external candidate and ranking pipeline. |
| UC-03 Acquire and normalize menu | Backend OCR and stored-menu retrieval implemented; upload UI remains pending. |
| UC-04 Calculate cost and budget fit | Implemented after menu selection. |
| UC-05 Assess review reliability | Implemented with two methods, combined mode and safe fallback. |
| UC-06 Rank and explain results | Implemented with candidate validation and deterministic fallback. |
| UC-07 View and compare results | Implemented with ranked cards, comparison, menu, warnings and map in direct search. |
| UC-08 Submit feedback and refine | Implemented for session reranking and pending data corrections; administrative verification/merge remains outside this feature. |

## 5. Verified integration state

- Frontend tests and production build pass.
- Backend tests for data, discovery, OCR, recommendation, review reliability and feedback/refinement pass.
- Local smoke test confirms recommendation, normalized menu retrieval and combined review analysis through the routers registered in `main.py`.
- Automated tests use fake/local agents and do not transmit request data to external AI services.
