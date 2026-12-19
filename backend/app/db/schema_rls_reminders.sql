-- Tenant policy for reminders_sent (schema_reminders.sql).
ALTER TABLE reminders_sent ENABLE ROW LEVEL SECURITY;
ALTER TABLE reminders_sent FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON reminders_sent;
CREATE POLICY tenant_isolation ON reminders_sent
    USING (company_id = current_company())
    WITH CHECK (company_id = current_company());
