-- Tenant isolation, enforced by the database (CLAUDE.md rule 4).
--
-- Application code is expected to filter by company_id, but code forgets. Row
-- level security makes the database refuse to return another company's rows
-- even when a query omits the filter -- so a missing WHERE clause becomes an
-- empty result, never a data leak between two contractors.
--
-- How it works: app/db/session.py opens every request inside
--     SET LOCAL app.company_id = '<uuid>'
-- and each policy below compares that value with the row's company_id.
--
-- The setting is read with the `missing_ok` form and NULLIF, so that a
-- connection which never set a tenant matches nothing at all. Failing closed
-- is the point: an unscoped query returns zero rows rather than everything.
--
-- FORCE is required because these tables are owned by the same role the
-- application connects as, and an owner bypasses its own policies otherwise.

CREATE OR REPLACE FUNCTION current_company() RETURNS uuid
    LANGUAGE sql STABLE
    AS $$ SELECT NULLIF(current_setting('app.company_id', true), '')::uuid $$;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'projects', 'users', 'documents', 'drawing_register', 'chunks',
        'boq_items', 'consumption_norms', 'material_movements',
        'site_updates', 'daily_reports', 'plan_quantities', 'approvals', 'audit_log'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (company_id = current_company())'
            ' WITH CHECK (company_id = current_company())', t);
    END LOOP;
END $$;

-- `companies` is keyed by id rather than company_id.
ALTER TABLE companies ENABLE ROW LEVEL SECURITY;
ALTER TABLE companies FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON companies;
CREATE POLICY tenant_isolation ON companies
    USING (id = current_company())
    WITH CHECK (id = current_company());

-- `project_members` carries no company_id of its own; it is reachable only
-- through a project, which is already protected above.
ALTER TABLE project_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_members FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON project_members;
CREATE POLICY tenant_isolation ON project_members
    USING (project_id IN (SELECT id FROM projects))
    WITH CHECK (project_id IN (SELECT id FROM projects));
