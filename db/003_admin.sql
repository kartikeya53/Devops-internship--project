-- Privileged function. The role is checked inside the database, not taken from the token.
CREATE FUNCTION admin_job_stats() RETURNS TABLE (status text, jobs bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM users u WHERE u.id = current_uid() AND u.role = 'admin') THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN QUERY SELECT j.status, count(*) FROM jobs j GROUP BY j.status;
END $$;
REVOKE EXECUTE ON FUNCTION admin_job_stats() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION admin_job_stats() TO app_api;
