-- Local roles and database ownership (ADR-006). Applied by ./kino db up|migrate|test|reset.
-- Safe to repeat. Passwords arrive as container environment variables, never as arguments.
\getenv migrator_password KINO_DB_MIGRATOR_PASSWORD
\getenv app_password KINO_DB_APP_PASSWORD

-- A failing statement must not write the password to the server log.
SET log_min_error_statement = panic;

SELECT format('CREATE ROLE %I', name)
FROM unnest(ARRAY['kino_migrator', 'kino_app']) AS name
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = name)
\gexec

ALTER ROLE kino_migrator
  LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  PASSWORD :'migrator_password';
ALTER ROLE kino_app
  LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  PASSWORD :'app_password';

-- Neither role may inherit from another role or be granted to one (drift repair).
SELECT format('REVOKE %I FROM %I GRANTED BY %I CASCADE',
              granted.rolname, member.rolname, grantor.rolname)
FROM pg_auth_members AS membership
JOIN pg_roles AS granted ON granted.oid = membership.roleid
JOIN pg_roles AS member ON member.oid = membership.member
JOIN pg_roles AS grantor ON grantor.oid = membership.grantor
WHERE granted.rolname IN ('kino_migrator', 'kino_app')
   OR member.rolname IN ('kino_migrator', 'kino_app')
\gexec

-- The database owner may create schemas and manage schema public (pg_database_owner).
ALTER DATABASE :"DBNAME" OWNER TO kino_migrator;
REVOKE ALL ON DATABASE :"DBNAME" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"DBNAME" TO kino_app;
