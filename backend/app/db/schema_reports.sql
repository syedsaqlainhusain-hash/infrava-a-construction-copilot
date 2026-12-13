-- Daily Site Report: what the agent extracts, and what it is compared against.

-- Each update keeps its own structured extraction. Re-reading it is cheap and
-- deterministic; re-asking the model is neither, and a report rebuilt after an
-- edit must not quietly change the numbers of updates nobody touched.
ALTER TABLE site_updates ADD COLUMN IF NOT EXISTS extracted jsonb;

-- Which day a report covers is decided by the site's local date, so the index
-- that finds a day's updates is on the timestamp it is derived from.
CREATE INDEX IF NOT EXISTS site_updates_day_idx
    ON site_updates (company_id, project_id, received_at);

ALTER TABLE daily_reports ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE daily_reports ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now();

-- The day's planned quantities, per activity. Without a row here an activity
-- is simply not compared: the report says no plan is on record rather than
-- treating "no plan" as a plan of zero and declaring everything ahead.
CREATE TABLE IF NOT EXISTS plan_quantities (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id  uuid NOT NULL REFERENCES companies(id),
    project_id  uuid NOT NULL REFERENCES projects(id),
    on_date     date NOT NULL,
    activity    text NOT NULL,
    quantity    numeric NOT NULL,
    unit        text NOT NULL DEFAULT '',
    UNIQUE (project_id, on_date, activity)
);

-- Its tenant policy lives in schema_rls.sql with every other table's,
-- because that file runs after this one and defines current_company().
