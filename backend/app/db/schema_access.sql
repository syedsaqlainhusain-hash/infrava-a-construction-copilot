-- Sign-in with Clerk, and correcting site entries.

-- A person who signs in with Clerk, or only uses Telegram, has no Infrava
-- password. NULL means "no password login", and authenticate() treats it
-- exactly like a wrong password.
ALTER TABLE auth_credentials ALTER COLUMN password_hash DROP NOT NULL;

-- Which Clerk account is which Infrava user. Read before the company is
-- known, so outside the tenant policies, like auth_credentials. Written the
-- first time a Clerk account with a verified, invited email signs in.
CREATE TABLE IF NOT EXISTS clerk_links (
    clerk_user_id text PRIMARY KEY,
    user_id       uuid NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    company_id    uuid NOT NULL REFERENCES companies(id),
    linked_at     timestamptz NOT NULL DEFAULT now()
);

-- A site update found to be wrong is corrected or excluded, never deleted:
-- the original message stays, and so does what it said before.
ALTER TABLE site_updates ADD COLUMN IF NOT EXISTS excluded_at timestamptz;

CREATE TABLE IF NOT EXISTS site_update_corrections (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id    uuid NOT NULL REFERENCES companies(id),
    project_id    uuid NOT NULL REFERENCES projects(id),
    update_id     uuid NOT NULL REFERENCES site_updates(id),
    before        jsonb,
    after         jsonb,
    excluded      boolean NOT NULL DEFAULT false,
    reason        text NOT NULL,
    corrected_by  uuid REFERENCES users(id),
    corrected_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS site_update_corrections_update_idx
    ON site_update_corrections (company_id, update_id);
