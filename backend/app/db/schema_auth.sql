-- Sign-in credentials.
--
-- Deliberately NOT under row-level security, and deliberately a separate table
-- from `users`.
--
-- Logging in is the one operation that happens before a tenant is known: a
-- person types an email address, and the company they belong to is the
-- *answer*, not an input. A credentials table inside the tenant policies could
-- never be read at that moment -- the policies would need a company_id that
-- only a successful lookup could supply.
--
-- Keeping credentials out of the tenant tables also means profile data in
-- `users` stays isolated per company while the password hash lives in one
-- narrow table that nothing else joins to.
--
-- Only `authenticate_by_email` reads this table, and it returns the hash to be
-- verified in Python, never compares passwords in SQL.

CREATE TABLE IF NOT EXISTS auth_credentials (
    user_id       uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    company_id    uuid NOT NULL REFERENCES companies(id),
    email         text NOT NULL,
    password_hash text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);

-- Email identifies a person globally, so sign-in needs no company first.
-- Stored lower-cased by the application; the index enforces it either way.
CREATE UNIQUE INDEX IF NOT EXISTS auth_credentials_email_idx
    ON auth_credentials (lower(email));
