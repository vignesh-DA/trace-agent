\getenv ro_password RO_PASSWORD
CREATE ROLE trace_ro LOGIN PASSWORD :'ro_password';
ALTER ROLE trace_ro SET default_transaction_read_only = on;
ALTER ROLE trace_ro SET statement_timeout = '5s';
ALTER ROLE trace_ro SET search_path = ro_views;
REVOKE ALL ON DATABASE postgres FROM PUBLIC;
GRANT CONNECT ON DATABASE postgres TO trace_ro;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
CREATE SCHEMA app;
CREATE SCHEMA ro_views;
CREATE TABLE app.events(incident_id text, source text, payload jsonb NOT NULL, PRIMARY KEY(incident_id,source));
CREATE TABLE app.ground_truth(incident_id text PRIMARY KEY,answer jsonb NOT NULL);
CREATE VIEW ro_views.events WITH (security_barrier=true) AS SELECT incident_id,source,payload FROM app.events;
GRANT USAGE ON SCHEMA ro_views TO trace_ro;
GRANT SELECT ON ro_views.events TO trace_ro;
