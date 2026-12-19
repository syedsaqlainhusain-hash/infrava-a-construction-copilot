-- Reminders (app/reminders.py).

-- A person can switch them off for themselves ("reminders off" in the chat).
-- A project's own switch is projects.settings ->> 'reminders'.
ALTER TABLE users ADD COLUMN IF NOT EXISTS reminders boolean NOT NULL DEFAULT true;

-- One row per reminder sent. The key is what stops a second one: the row is
-- claimed before sending, so a restart cannot repeat it.
CREATE TABLE IF NOT EXISTS reminders_sent (
    company_id uuid NOT NULL REFERENCES companies(id),
    project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       text NOT NULL CHECK (kind IN ('missing_info', 'not_approved')),
    on_date    date NOT NULL,
    error      text,
    sent_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, user_id, kind, on_date)
);
