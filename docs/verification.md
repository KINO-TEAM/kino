# Verification status

2026-12-15, local macOS arm64.

## Completed

- `./kino bootstrap`: isolated uv/pnpm and managed Python installed; frozen dependency installation passed.
- `./kino doctor`: runtime versions and local Git repository checked.
- `./kino check`: Ruff lint/format, **23 pytest cases**, canonical links, architecture rules, toolchain consistency and Prettier passed.
- Negative fixtures: private/relative imports, cycles, domain infrastructure imports, Agent DB imports, broken links and version drift are rejected.
- No product Python files: explicitly reported as NOT IMPLEMENTED, not silently treated as product verification.

## Environment findings

Existing Anaconda 3.12.2 crashed inside readline during pytest. Product-independent tests now use isolated uv-managed Python 3.12.16 under .tools/python. Global Python and shell configuration were not modified. pnpm 10.34.10 runs through installed Node 24 instead of the incompatible bundled launcher. Dependencies and tool versions are committed via lockfiles/configuration.

## Harness hardening (2026-12-15, cloud Linux x86_64)

- Launcher accepts Python 3.10+ (`KINO_PYTHON` → `python3.12` → `python3`); project tests still use uv-managed 3.12.16.
- New negative fixtures: entry points importing module internals, domain importing its own outer layers, old launcher Python.
- `./kino check` with Node 24.24.0: 37 pytest cases and all static checks passed; bootstrap also ran with a Python 3.13 launcher.

## Mac·Windows(WSL2) compatibility (2026-12-16, cloud Linux x86_64)

- `.gitattributes` fixes LF for all text files; `./kino check` now rejects CRLF in harness-owned text files and a missing LF rule.
- `./kino doctor`/all commands stop on native Windows shells (win32/cygwin/msys or `MSYSTEM`) and warn on WSL1 or a repository under `/mnt/<drive>`.
- `./kino check` with Node 24.24.0: 47 pytest cases and all static checks passed. Detection was tested with fixtures, not on a real Windows/WSL2 machine.

## Local database (2026-12-16, cloud Linux x86_64)

- Docker 29.9.3, Compose v5.7.1, image `postgres:17.12-trixie`.
- `./kino db up` created `.env` (mode 600, random password) and waited for the healthcheck; `./kino db psql` returned PostgreSQL 17.12; a host-side client logged in with the `.env` password and a wrong password was rejected.
- A table survived `./kino db down` + `up`; `./kino db reset --yes` removed it; `reset` without `--yes` refused.
- Pytest fixtures cover Docker detection per platform, `.env` creation without overwrite, masked URL and the compose version pin. Not run on a real Mac or WSL2 machine. No product schema, migration, seed or RLS exists yet.

## Remote verification

GitHub Actions on a clean Ubuntu runner: bootstrap and all checks passed for initial commit `25fee24`. [Run evidence](https://github.com/KINO-TEAM/kino/actions/runs/49561959342).

## Pending

Product API/GUI, product schema/RLS on PostgreSQL, migration, seed, real-time KDS, recovery, AI behavioral executions, receipts and live-store verification: not implemented/tested.
Team policy decided in ADR-002 (PR + CI required, Codex review, squash only). GitHub-side settings (branch protection, squash-only, secret scanning/push protection) are applied by a repository admin in GitHub settings and are not verified by the harness. CODEOWNERS: not configured.
