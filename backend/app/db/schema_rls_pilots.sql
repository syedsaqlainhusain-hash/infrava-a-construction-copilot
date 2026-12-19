-- pilot_requests holds strangers' names, emails and phone numbers. Only a
-- transaction opened with platform() in app/db/session.py can see them.
ALTER TABLE pilot_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE pilot_requests FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS platform_only ON pilot_requests;
CREATE POLICY platform_only ON pilot_requests
    USING (current_setting('app.platform', true) = 'on')
    WITH CHECK (current_setting('app.platform', true) = 'on');
