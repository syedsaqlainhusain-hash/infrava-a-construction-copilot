-- Demo companies (app/demo.py): what a visitor who signs up gets.

-- A company created for a visitor, not a customer. It sends no email, adds
-- no people or phone numbers, and has daily limits.
ALTER TABLE companies ADD COLUMN IF NOT EXISTS is_demo boolean NOT NULL DEFAULT false;

-- Model-backed requests per company per day, for the demo limit.
CREATE TABLE IF NOT EXISTS model_usage (
    company_id uuid NOT NULL REFERENCES companies(id),
    day        date NOT NULL,
    calls      integer NOT NULL DEFAULT 0,
    PRIMARY KEY (company_id, day)
);
