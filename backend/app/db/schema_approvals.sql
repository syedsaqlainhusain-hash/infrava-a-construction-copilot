-- Additions to `approvals` for the queue a person actually works from.
--
-- project_id: an approver works a project, not a company. Nullable, because
-- some approvals (a procurement change, say) are company-level.
--
-- title and detail: what the approver is deciding about, stored at the moment
-- the workflow paused. Reading it back out of the checkpoint would couple the
-- queue to LangGraph's internal format, and would show the request as it is
-- now rather than as it was when it was raised.
-- item_id becomes nullable. An approval is raised at the moment a workflow
-- pauses, which is before the thing being approved exists as a row: the draft
-- daily report lives in the checkpoint until someone approves it. Requiring an
-- item_id would force a half-finished `daily_reports` row to be written purely
-- to satisfy the constraint, and that row would then look like a real report.
ALTER TABLE approvals ALTER COLUMN item_id DROP NOT NULL;

ALTER TABLE approvals ADD COLUMN IF NOT EXISTS project_id uuid REFERENCES projects(id);
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS title text;
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS detail text;
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now();

-- A paused workflow re-runs its node from the top when it resumes, so the
-- approval node would insert a second row for the same pause. One pending
-- approval per thread, enforced by the database rather than by remembering.
CREATE UNIQUE INDEX IF NOT EXISTS approvals_one_pending_per_thread
    ON approvals (thread_id) WHERE status = 'pending';

-- The queue is read by "what is waiting on me", oldest first.
CREATE INDEX IF NOT EXISTS approvals_pending_idx
    ON approvals (company_id, status, created_at);
