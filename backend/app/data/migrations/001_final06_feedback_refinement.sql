ALTER TABLE decision_runs ADD COLUMN parent_decision_run_id TEXT
    REFERENCES decision_runs(id) ON DELETE SET NULL;
ALTER TABLE decision_runs ADD COLUMN iteration INTEGER NOT NULL DEFAULT 1
    CHECK (iteration >= 1);
ALTER TABLE decision_runs ADD COLUMN applied_feedback_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE decision_runs ADD COLUMN excluded_restaurant_ids_json TEXT NOT NULL DEFAULT '[]';

ALTER TABLE feedback_submissions ADD COLUMN feedback_kind TEXT NOT NULL
    DEFAULT 'data_correction'
    CHECK (feedback_kind IN ('session_refinement', 'data_correction'));
ALTER TABLE feedback_submissions ADD COLUMN actor_id TEXT;
ALTER TABLE feedback_submissions ADD COLUMN context_patch_json TEXT;
ALTER TABLE feedback_submissions ADD COLUMN applied_decision_run_id TEXT
    REFERENCES decision_runs(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_decision_runs_parent
ON decision_runs(parent_decision_run_id, iteration);

CREATE INDEX IF NOT EXISTS idx_feedback_decision_type
ON feedback_submissions(decision_run_id, feedback_type, target_id);
