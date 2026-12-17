-- Tenant policy for model_usage (schema_demo.sql).
ALTER TABLE model_usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE model_usage FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON model_usage;
CREATE POLICY tenant_isolation ON model_usage
    USING (company_id = current_company())
    WITH CHECK (company_id = current_company());
