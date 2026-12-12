-- Infrava core schema. Every row is scoped by company_id (tenant).
--
-- This file is the part that runs on any PostgreSQL 16. Semantic (vector)
-- search is an optional upgrade in schema_vector.sql, because pgvector needs
-- to be compiled and is not present in every install -- notably the Windows
-- binary distribution used for local development. Without it the product
-- still works: retrieval falls back to full-text search, which is what
-- answers an exact drawing or clause reference anyway.
-- gen_random_uuid() is built into PostgreSQL 13+, so no extension is needed
-- here. That matters: pgcrypto is untrusted and would force every migration
-- to run as a superuser rather than as the application's own role.

CREATE TABLE companies (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name        text NOT NULL,
    settings    jsonb NOT NULL DEFAULT '{}',
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE projects (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id  uuid NOT NULL REFERENCES companies(id),
    name        text NOT NULL,
    location    text,
    client      text,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id  uuid NOT NULL REFERENCES companies(id),
    name        text NOT NULL,
    phone       text UNIQUE,
    email       text UNIQUE,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE project_members (
    project_id  uuid NOT NULL REFERENCES projects(id),
    user_id     uuid NOT NULL REFERENCES users(id),
    role        text NOT NULL CHECK (role IN ('site_engineer','project_manager','qs','store_keeper','admin')),
    PRIMARY KEY (project_id, user_id)
);

-- Documents and search
CREATE TABLE documents (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id  uuid NOT NULL REFERENCES companies(id),
    project_id  uuid NOT NULL REFERENCES projects(id),
    doc_type    text NOT NULL CHECK (doc_type IN ('drawing','spec','boq','contract','mom','letter','other')),
    title       text NOT NULL,
    discipline  text,
    file_url    text NOT NULL,
    file_hash   text NOT NULL,
    uploaded_by uuid REFERENCES users(id),
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (project_id, file_hash)
);

CREATE TABLE drawing_register (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id     uuid NOT NULL REFERENCES companies(id),
    project_id     uuid NOT NULL REFERENCES projects(id),
    document_id    uuid NOT NULL REFERENCES documents(id),
    drawing_number text NOT NULL,
    title          text,
    revision       text NOT NULL,
    revision_date  date,
    status         text NOT NULL DEFAULT 'current' CHECK (status IN ('current','superseded'))
);

CREATE TABLE chunks (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id  uuid NOT NULL REFERENCES companies(id),
    project_id  uuid NOT NULL REFERENCES projects(id),
    document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page        int,
    clause      text,
    revision    text,
    content     text NOT NULL,
    -- `embedding vector(1024)` is added by schema_vector.sql when pgvector
    -- is installed. 'english' rather than 'simple' so that stemming matches
    -- "casting" to "cast"; exact identifiers like B-412 are unaffected.
    tsv         tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
);
CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv);
CREATE INDEX chunks_project_idx ON chunks (company_id, project_id);

-- BOQ, plan and materials
CREATE TABLE boq_items (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id  uuid NOT NULL REFERENCES companies(id),
    project_id  uuid NOT NULL REFERENCES projects(id),
    item_code   text NOT NULL,
    description text NOT NULL,
    unit        text NOT NULL,
    quantity    numeric NOT NULL,
    rate_inr    numeric
);

CREATE TABLE consumption_norms (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id    uuid NOT NULL REFERENCES companies(id),
    project_id    uuid REFERENCES projects(id),   -- NULL = company-wide default
    activity      text NOT NULL,
    material      text NOT NULL,
    qty_per_unit  numeric NOT NULL,
    source        text                            -- mix design ref, rate analysis, etc.
);

CREATE TABLE material_movements (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id   uuid NOT NULL REFERENCES companies(id),
    project_id   uuid NOT NULL REFERENCES projects(id),
    movement     text NOT NULL CHECK (movement IN ('received','issued','returned','stock_count')),
    material     text NOT NULL,
    quantity     numeric NOT NULL,
    unit         text NOT NULL,
    challan_no   text,
    on_date      date NOT NULL,
    source_update_id uuid,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- Site updates and daily reports
CREATE TABLE site_updates (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id  uuid NOT NULL REFERENCES companies(id),
    project_id  uuid NOT NULL REFERENCES projects(id),
    sender_id   uuid REFERENCES users(id),
    channel     text NOT NULL CHECK (channel IN ('whatsapp','web','email')),
    kind        text NOT NULL CHECK (kind IN ('text','voice','photo','file')),
    external_id text UNIQUE,                     -- e.g. WhatsApp message id, for dedupe
    file_url    text,
    transcript  text,
    received_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE daily_reports (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id   uuid NOT NULL REFERENCES companies(id),
    project_id   uuid NOT NULL REFERENCES projects(id),
    report_date  date NOT NULL,
    data         jsonb NOT NULL,
    status       text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','awaiting_approval','approved','sent')),
    approved_by  uuid REFERENCES users(id),
    pdf_url      text,
    UNIQUE (project_id, report_date)
);

-- Approvals and audit
CREATE TABLE approvals (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id   uuid NOT NULL REFERENCES companies(id),
    item_type    text NOT NULL,
    item_id      uuid NOT NULL,
    thread_id    text NOT NULL,                  -- LangGraph thread to resume
    requested_from uuid REFERENCES users(id),
    status       text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
    decided_by   uuid REFERENCES users(id),
    decided_at   timestamptz,
    comment      text
);

CREATE TABLE audit_log (
    id          bigserial PRIMARY KEY,
    company_id  uuid NOT NULL REFERENCES companies(id),
    actor       text NOT NULL,                   -- 'user:<id>' or 'agent:<name>'
    action      text NOT NULL,
    item_type   text,
    item_id     uuid,
    detail      jsonb,
    trace_id    text,
    at          timestamptz NOT NULL DEFAULT now()
);
