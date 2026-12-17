-- Everything the backend needs beyond the first three agents' core tables:
-- reconciliation, people and roles, WhatsApp, outgoing mail.
--
-- Additive only. Every statement is safe on a database that already holds
-- data, because the pilot database will.
--
-- Tenant policies for the new tables are in schema_rls_platform.sql, which
-- runs after schema_rls.sql has defined current_company().

-- ------------------------------------------------------------ people

-- A company admin adds users and projects and sets norms. The first user of a
-- company is made admin by the application (app/auth.py), so a new company is
-- never left with nobody able to manage it.
ALTER TABLE users ADD COLUMN IF NOT EXISTS is_admin boolean NOT NULL DEFAULT false;

-- Which project a WhatsApp message is about, for someone on more than one.
-- Chosen by the person ("project 2"), never guessed from the text.
ALTER TABLE users ADD COLUMN IF NOT EXISTS active_project_id uuid REFERENCES projects(id);

-- A WhatsApp message arrives with a phone number and nothing else. Like
-- auth_credentials, this lookup has to happen before the company is known,
-- so it lives outside the tenant policies, holds only the mapping, and is
-- written by the application whenever a user's phone changes.
--
-- Phones are stored as digits only, country code first (919812345678): the
-- form WhatsApp sends in `from`.
CREATE TABLE IF NOT EXISTS phone_directory (
    phone       text PRIMARY KEY,
    user_id     uuid NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    company_id  uuid NOT NULL REFERENCES companies(id)
);

-- ------------------------------------------------------------ projects

-- Who receives the approved daily report. Empty means "approved, not sent".
ALTER TABLE projects ADD COLUMN IF NOT EXISTS report_recipients text[] NOT NULL DEFAULT '{}';
ALTER TABLE projects ADD COLUMN IF NOT EXISTS settings jsonb NOT NULL DEFAULT '{}';

-- ------------------------------------------------------------ norms

-- A norm needs units on both sides to be usable: "8 bags of cement per m3 of
-- RCC" is three facts, and a norm with only the number in it cannot be
-- checked against work reported in m2.
ALTER TABLE consumption_norms ADD COLUMN IF NOT EXISTS unit text NOT NULL DEFAULT '';
ALTER TABLE consumption_norms ADD COLUMN IF NOT EXISTS work_unit text NOT NULL DEFAULT '';
-- Other names site uses for the same activity ("slab casting", "RCC slab").
-- Matching is exact against these, case-insensitive; never fuzzy, because a
-- wrong match produces a confident, wrong wastage figure.
ALTER TABLE consumption_norms ADD COLUMN IF NOT EXISTS aliases text[] NOT NULL DEFAULT '{}';
ALTER TABLE consumption_norms ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now();

CREATE UNIQUE INDEX IF NOT EXISTS consumption_norms_one_per_pair
    ON consumption_norms (
        company_id,
        coalesce(project_id, '00000000-0000-0000-0000-000000000000'::uuid),
        lower(activity),
        lower(material)
    );

CREATE INDEX IF NOT EXISTS material_movements_period_idx
    ON material_movements (company_id, project_id, on_date);

-- Who entered a movement by hand (a store keeper's stock count, say), when it
-- did not come from a site update.
ALTER TABLE material_movements ADD COLUMN IF NOT EXISTS entered_by uuid REFERENCES users(id);

-- ------------------------------------------------------------ reconciliation

-- Each run is kept, with the exact inputs' result, so a figure quoted in a
-- meeting can be traced to the run that produced it even after more updates
-- arrive and the same period would now reconcile differently.
CREATE TABLE IF NOT EXISTS reconciliation_runs (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id    uuid NOT NULL REFERENCES companies(id),
    project_id    uuid NOT NULL REFERENCES projects(id),
    period_from   date NOT NULL,
    period_to     date NOT NULL,
    tolerance_pct numeric NOT NULL,
    result        jsonb NOT NULL,
    flagged       int NOT NULL DEFAULT 0,
    created_by    uuid REFERENCES users(id),
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS reconciliation_runs_project_idx
    ON reconciliation_runs (company_id, project_id, created_at DESC);

-- ------------------------------------------------------------ BOQ

ALTER TABLE boq_items ADD COLUMN IF NOT EXISTS document_id uuid REFERENCES documents(id) ON DELETE CASCADE;
ALTER TABLE boq_items ADD COLUMN IF NOT EXISTS sheet text;
ALTER TABLE boq_items ADD COLUMN IF NOT EXISTS row_number int;
ALTER TABLE boq_items ADD COLUMN IF NOT EXISTS amount_inr numeric;
CREATE INDEX IF NOT EXISTS boq_items_project_idx ON boq_items (company_id, project_id);

CREATE INDEX IF NOT EXISTS drawing_register_number_idx
    ON drawing_register (company_id, project_id, lower(drawing_number));

-- ------------------------------------------------------------ messages

-- Every message received on WhatsApp, whatever it turned out to be. Site
-- updates are also in site_updates; questions are only here. The unique
-- external id is what makes WhatsApp's redeliveries harmless.
CREATE TABLE IF NOT EXISTS inbound_messages (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id   uuid NOT NULL REFERENCES companies(id),
    user_id      uuid REFERENCES users(id),
    project_id   uuid REFERENCES projects(id),
    channel      text NOT NULL DEFAULT 'whatsapp',
    external_id  text NOT NULL UNIQUE,
    kind         text NOT NULL,
    body         text,
    file_url     text,
    intent       text,
    reply        text,
    status       text NOT NULL DEFAULT 'received'
                 CHECK (status IN ('received', 'answered', 'failed')),
    received_at  timestamptz NOT NULL DEFAULT now()
);

-- Everything Infrava sends out of the company, and whether it went. A report
-- approved but not delivered must be visibly so.
CREATE TABLE IF NOT EXISTS outbound_messages (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id   uuid NOT NULL REFERENCES companies(id),
    project_id   uuid REFERENCES projects(id),
    channel      text NOT NULL CHECK (channel IN ('email', 'whatsapp')),
    recipient    text NOT NULL,
    subject      text,
    body         text NOT NULL,
    item_type    text,
    item_id      uuid,
    status       text NOT NULL CHECK (status IN ('sent', 'failed')),
    error        text,
    created_at   timestamptz NOT NULL DEFAULT now()
);
