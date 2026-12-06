# Feedback and Refinement UI (FINAL-06)

Public API: `mountFeedbackRefinement(container, options)` from `index.js`.

The page requires the current `rankedResult.decisionRunId`, `searchContext`, and ranked restaurants. Session feedback calls `/api/v1/recommendations/refine`; the returned child decision replaces the visible ranking while the app keeps a local snapshot for “return to previous result”. Data corrections call `/api/v1/feedback` and show `Đang chờ xác minh`; they never claim that shared data was updated.

UI classes use the `.feedback-` prefix and only shared design tokens. The form includes labels, keyboard focus, loading/error/success states, responsive layouts, and prevents double submission.
