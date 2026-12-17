-- Tenant policy for site_update_corrections (schema_access.sql).
-- clerk_links is deliberately absent: it is read before a company is known.
ALTER TABLE site_update_corrections ENABLE ROW LEVEL SECURITY;
ALTER TABLE site_update_corrections FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON site_update_corrections;
CREATE POLICY tenant_isolation ON site_update_corrections
    USING (company_id = current_company())
    WITH CHECK (company_id = current_company());
