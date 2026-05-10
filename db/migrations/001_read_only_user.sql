-- db/migrations/001_read_only_user.sql
-- Run once after loading medicore_data.sql
-- Creates a read-only role for production DB access

CREATE ROLE medicore_readonly WITH LOGIN PASSWORD 'readpass';
GRANT CONNECT ON DATABASE medicore TO medicore_readonly;
GRANT USAGE ON SCHEMA public TO medicore_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO medicore_readonly;

-- Ensure future tables are also read-only
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT ON TABLES TO medicore_readonly;
