-- Pilot requests: what the form on the public site saves (app/pilots.py).

-- Belongs to no company, because the company does not exist yet. So instead
-- of a tenant policy it has a policy of its own (schema_rls_pilots.sql): rows
-- are visible only to code that has declared itself to be acting for
-- Infrava's owner, never to a tenant connection.
CREATE TABLE IF NOT EXISTS pilot_requests (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_name text NOT NULL,
    contact_name text NOT NULL,
    contact_role text NOT NULL DEFAULT '',
    email        text NOT NULL,
    phone        text NOT NULL DEFAULT '',
    project_name text NOT NULL DEFAULT '',
    location     text NOT NULL DEFAULT '',
    status       text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'approved', 'declined')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    decided_at   timestamptz,
    decided_by   text,
    -- The company made for them on approval.
    company_id   uuid REFERENCES companies(id)
);
-- Pressing the button twice, or asking again next week, is one request.
CREATE UNIQUE INDEX IF NOT EXISTS pilot_requests_waiting_idx
    ON pilot_requests (lower(email)) WHERE status = 'new';
CREATE INDEX IF NOT EXISTS pilot_requests_created_idx ON pilot_requests (created_at DESC);
