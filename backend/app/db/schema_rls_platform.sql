-- Tenant policies for the tables added in schema_platform.sql.
-- Same rule as schema_rls.sql: fail closed, FORCE so the owner is bound too.
--
-- phone_directory is deliberately absent: like auth_credentials it is read
-- before a company is known, and it holds nothing but the mapping.

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'reconciliation_runs', 'inbound_messages', 'outbound_messages'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (company_id = current_company())'
            ' WITH CHECK (company_id = current_company())', t);
    END LOOP;
END $$;
