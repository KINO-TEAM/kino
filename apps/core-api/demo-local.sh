#!/usr/bin/env bash
# A fresh disposable PostgreSQL for the synthetic POS workflow. No cloud credentials.
set +x
set -euo pipefail
cd "$(dirname "$0")/../.."
test -x .venv/bin/python || { echo 'Run ./kino bootstrap first' >&2; exit 1; }
project="kino-demo-$(openssl rand -hex 6)"
DEMO_ADMIN_PASSWORD=$(openssl rand -hex 32)
export DEMO_ADMIN_PASSWORD
demo_compose() {
  docker compose --env-file /dev/null -p "$project" -f apps/core-api/compose.demo.yaml "$@"
}
demo_psql() {
  demo_compose exec -T db psql -X -U postgres -d kino_demo -v ON_ERROR_STOP=1 "$@"
}
trap 'demo_compose down' EXIT
demo_compose up -d --wait
# Exercise the default execute grants some projects apply to new public functions.
demo_psql -q <<'SQL'
CREATE ROLE anon;
CREATE ROLE authenticated;
CREATE ROLE service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS
  TO anon, authenticated, service_role;
SQL
env -i PATH="$PATH" .venv/bin/python apps/core-api/demo_db.py sql | demo_psql -q
app_pass=$(openssl rand -hex 32)
printf '%s\n%s\n' "$app_pass" "$app_pass" | demo_psql -c '\password kino_app'
(
  unset DEMO_ADMIN_PASSWORD
  KINO_DEMO_PASSWORD=$app_pass
  export KINO_DEMO_PASSWORD
  .venv/bin/python apps/core-api/demo_db.py local
)
