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

## Backend foundation (2026-12-16, WSL2 Ubuntu x86_64)

- Docker 29.10.2, Compose v5.8.1, `postgres:17.12-trixie`, Python 3.12.16, SQLAlchemy 2.1.10, psycopg 3.3.10, Alembic 1.20.1, FastAPI 0.168.1.
- `./kino check`: 210 tests without a DB passed. `./kino db test`: 29 tests on real PostgreSQL passed. They cover migration upgrade/downgrade/upgrade, single head, model/migration drift, `kino_app` denied DDL and ungranted tables, commit/rollback, pool reuse without leaking a transaction-local setting, and UTC + KST columns.
- Deliberate violations made the tests fail: Unit of Work without commit, `kino_app` as a member of `kino_migrator`, model without migration, migration without GRANT.
- `./kino api`: `/health/ready` returned 200, 503 while the DB was stopped, and 200 again after restart without restarting the server.
- Fresh copy with its own Compose project: `bootstrap`, `db up`, `db migrate`, `db test` and `db reset --yes` ran in order. An existing `.env` and volume also upgraded in place without `reset`.
- Review fixes: settings errors carry no `.env` value in text, structured data or chained exceptions; Alembic and integration tests refuse a non-local target before connecting (a decoy server saw no connection) and check the real peer address again after connecting; `./kino db up` revoked deliberately added role memberships; KST columns stay readable after an UPDATE block; SQL parameters are hidden in errors.
- Inside the Codex sandbox (0.178.0) sockets and Docker are blocked: DB tests cannot run and `TestClient` hangs even with a minimal app without KINO code. Run these outside the sandbox.
- Not tested: macOS, the new GitHub Actions `database` job, load, production roles. Store isolation was added later, see the next section.

## Store access and isolation (2026-12-17, WSL2 Ubuntu x86_64)

- PyJWT 2.15.1; other versions as in the section above. Only fake stores and users were used.
- `./kino check`: 293 tests without a DB passed. `./kino db test` in an isolated copy: 96 tests on real PostgreSQL 17.12 passed.
- As `kino_app`, with the store condition left out on purpose: reading, changing and deleting another store's rows found nothing; inserting into it, moving a row to it or overwriting it through `ON CONFLICT` was rejected; writes to the own store worked. The table was a test table with the same policy as a real store table.
- Store context: never set (NULL), left over after a transaction (empty string) and explicitly set to nothing all showed no rows; a non-UUID value raised an error; nothing leaked through a reused connection.
- A removed member got 404 and a demoted owner got 403 on the next request with the same token. A transaction already open when the membership was removed finished normally.
- Catalog checks fail when a store table lacks RLS or has another policy condition, and when `kino_app` gets a way around RLS (ADR-008 lists them).
- Deliberate violations in an isolated copy made tests fail, one at a time: no empty-string handling, session-wide context, RLS off, no membership check, no permission check, no store context, development flag ignored, TRUNCATE granted.
- Isolated copy with its own Compose project: `db up`, `db migrate`, `db seed` twice, `db reset --yes`, downgrade to base and upgrade again. A running API with a temporary test route returned 200, 403, 404 and 401 as expected, 401 without `KINO_ENV=development`, and refused to start with a remote DB host.
- Codex review fixes, isolated copy: with the whole `.env` plus `KINO_ENV=development` exported, the normal server answered 401 to a valid dev token; the dev server answered 200, 404 for another store and 401 for `exp=Infinity`.
- Same copy, `./kino api` started from a shell holding every `KINO_*` value, `PGHOSTADDR` and `UV_ENV_FILE`: `/proc/<pid>/environ` of uv, uvicorn and its workers had no admin or migrator password. Without the fix, `uv run` reloaded `.env` through `UV_ENV_FILE` and `docker compose exec --env NAME` resolved the migrator password from `.env`.
- Unrelated rows in `access.*` survived the store access and API integration tests.
- Not tested: macOS, load, production roles, a real login provider, MCP access, and catalog/orders tables (they do not exist yet).

## Shared writes and contract consumers (2026-12-17, WSL2 Ubuntu)

Working tree based on `ee459349`, after an independent review and its fixes. Synthetic data only; a separate copy, Compose project and port, so the development DB was not touched.

- `./kino check` passed: 333 Python cases without a DB, 39 web cases, static checks, secret scan, formatting and web type checking. `./kino db test` passed 175 cases on PostgreSQL 17.12.
- Keyed writes: parallel requests with one key, replay, different input, refusal and retry, expired keys, cleanup races, cross-store and cross-actor writes, permission revocation, immutable success, replay of older result versions, refusal of withdrawn fields or versions, and downgrade refusal on nonempty tables.
- Keyless changes: audit and Outbox commit with the change, rejection leaves nothing, missing version is refused, and an unconfirmed commit is reported as unconfirmed.
- Early commit inside a handler was tried through the Session, the Connection, the driver and SQL (`COMMIT`, `END`, `COMMIT AND CHAIN`, after clearing the store context), with the error raised or swallowed. The database rejected each one and no business row remained.
- Connection loss is tested with a TCP relay that drops the app side when COMMIT is sent. Separately, disconnecting the DB container's network once during COMMIT: the app returned in-progress after 29.5 s and the database released the key after 29.9 s, with no record stored.
- Thirteen safeguards were removed one at a time (locks, guard trigger, RLS actor policy, timeouts, version lookup and others). At least one test failed each time.
- A cleanup role with only the documented grants and policy deleted an expired record and kept an active one. This was a manual check; no such role exists in migrations.
- Second independent review of `7612962`: four P1 findings were reproduced as failing tests, then fixed. Handlers that end the shared savepoint or return a `Rejection` now cancel the whole transaction; customer registration does not carry details to another number; unconfirmed payments keep their key per order. After the fixes `./kino check` passed 343 Python and 51 web cases, and `./kino db test` passed 259. Removing each of the 18 new conditions made at least one test fail.
- The re-review found a fifth P1: after a failed ORM flush, rows written through a connection obtained earlier survived a `BusinessRejected`. It was reproduced with keyed and keyless writes, then fixed with an outer savepoint. `./kino db test` passed 277.
- Not exercised: failover or replication lag, OS other than Linux for `tcp_user_timeout`, production secrets and roles, scheduled cleanup, Outbox delivery, real business endpoints, HTTP mapping of the new errors, GitHub CI. The 30-second limit is an initial value, not a measured one.

## Remote verification

GitHub Actions on a clean Ubuntu runner: bootstrap and all checks passed for initial commit `25fee24`. [Run evidence](https://github.com/KINO-TEAM/kino/actions/runs/49561959342).

## Pending

Menu/order API and GUI, menu/order tables, a real login provider, real-time KDS, recovery, AI behavioral executions, receipts and live-store verification: not implemented/tested.
Team policy: ADR-002 and ADR-009 (PR + CI required, per-PR choice of implementation and review tools, squash only). GitHub-side settings (branch protection, squash-only, secret scanning/push protection) are applied by a repository admin in GitHub settings and are not verified by the harness. CODEOWNERS: not configured.

## 주문 저장 부하 기준선 (BASE-08, 2026-12-20)

- [검사 코드](../packages/business-core/tests/workflows/test_order_load_integration.py)는 `./kino db test`의 로컬 `kino_test`에서만 실행한다. 매번 새 합성 매장, 사용자, 메뉴를 만들고 종료 시 제거한다. 작업자 4개로 5회씩 두 조건을 측정하고 충돌 묶음마다 같은 키로 한 번 더 결과를 대조한다. 총 45회이며 외부 서비스 호출은 없다.
- Mac의 격리된 PostgreSQL 17에서 처음 측정한 결과다. 시작 장벽 직후부터 OrderService가 결과 또는 진행 중 오류를 반환할 때까지의 시간을 오름차순으로 정렬해 10번째와 19번째를 사용했다. 각 조건의 20건만 시간에 포함한다.

| 조건                | 중앙값에 해당하는 10번째 | 95백분위 | 진행 중 | 처음 저장 |
| ------------------- | -----------------------: | -------: | ------: | --------: |
| 매번 다른 키        |                 22.91 ms | 57.53 ms |       0 |        20 |
| 묶음 안에서 같은 키 |                  4.05 ms | 11.96 ms |      15 |         5 |

주문·항목·성공 기록·감사·발송 예약 각 25건, 중복 0건이었다. 같은 키 요청은 대부분 잠금 경합으로 먼저 돌아오므로 두 행을 처리량 순위로 비교할 수 없다. 실행 시점에 따라 경합 대신 성공 응답 재생이 일어날 수 있다. 지금은 공통 쓰기 경계를 유지한다. 이 측정은 운영 성능 기준이 아니며 병목 위치도 확정하지 않는다. 주문량을 늘리기 전에 실제 목표 지연을 정하고 주문 번호 대기와 SQL 실행 시간을 따로 측정한다.

## 첫 포장 주문 검증 (MVP-01, 2026-12-20 KST)

격리된 Mac 개발 환경에서 로컬 Core, PostgreSQL 17과 Chrome을 사용했다. 외부 모델과 실매장 서비스는 연결하지 않았다.

- [Core 통합 검사](../apps/core-api/tests/test_first_order.py)는 `./kino db test`에서 실행된다. 가짜 매장 A의 필수 옵션 누락을 거절한 뒤 23,900원 메뉴에 1,000원 옵션을 붙여 접수했다. 메뉴와 옵션 이름 및 단가를 바꾸고 새 앱 연결에서 확인했다. 새 견적은 33,000원, 기존 상세와 동일 키 응답은 24,900원이었다. 주문 ID·번호·줄의 옵션·영업일 합계가 유지됐고 장부에는 한 건만 남았다. 두 매장에 소속된 사용자도 B에서 A 주문을 읽거나 A 메뉴를 주문할 수 없었다.
- [화면 회귀 검사](../apps/web/src/pos/local-order.test.tsx)는 중복 클릭, 응답 유실과 본문 절단, 이탈 취소, 재시도 후 잠금 해제 및 저장 전 거절을 검증한다. [연결 검사](../apps/web/src/shared/api/local-session.test.tsx)는 다른 매장 인증을 거절하면 토큰 입력을 지우고 장부를 열지 않는지 확인한다.
- [브라우저 검사](../tests/pos_core_smoke.py)는 개발 매장 A에 단품 메뉴 한 개와 포장 주문 한 건을 남긴다. 저장 응답을 한 번 끊고 같은 키로 재확인한다. Chrome의 새 브라우저 문맥에서 한 행과 같은 ID·번호·금액을 확인하고 매장 B에서 조회되지 않는지 검사한다. 가격 변경은 위의 격리 DB 검사에서만 수행한다.

### 브라우저 검사 재현

다른 서비스가 없는 별도 로컬 환경과 [합성 매장 시드](../apps/web/README.md)를 사용한다. Chrome이 설치된 상태에서 루트의 `./kino api`와 웹 서버를 각각 별도 터미널에서 실행한다. 두 서버가 직접 실행한 로컬 개발 서버인지 확인한다. 세 번째 터미널에서는 저장소 루트에서 마지막 명령을 실행한다.

```sh
(cd apps/web && node_modules/.bin/vite --host 127.0.0.1 --port 5139 --strictPort)
.tools/uv/bin/uv run --locked --isolated --only-group pos-e2e python tests/pos_core_smoke.py --write-local-fixtures
```

### 실패 시 대응

- 첫 요청에서 [키 처리부](../apps/core-api/src/core_api/rest/keyed.py)가 저장 설정을 확인하고 업무 실행 전에 거부할 때만 `WRITE_UNAVAILABLE`을 보낸다. `WRITE_NOT_COMMITTED`는 [공통 쓰기 서비스](../packages/business-core/src/restaurant/access/service/writes.py)가 같은 DB에서 잠금 해제 후 성공 기록이 없음을 확인했을 때 보낸다. 이때는 주문서를 고칠 수 있다.
- 첫 접수의 응답을 잃었다면 뒤이은 요청의 거절만으로 첫 접수가 실패했다고 판단하지 않는다. 같은 주문서의 키와 입력을 유지한다. 일반 서버 오류, 본문 절단과 진행 중 응답도 확인 대상이다. 경고를 무시하고 창을 닫으면 키는 복구되지 않는다.

새 접수를 멈추고 해당 매장과 영업일 장부에서 번호·총액·주문 ID를 먼저 확인한다. 응답만 잃었다면 열린 주문서에서 같은 키로 다시 확인한다. 키를 잃었으면 주문을 다시 입력하기 전에 저장 기록을 대조한다. 접수 여부를 확인하지 못한 상태에서 새 키로 재접수하지 않는다. 문제가 해결될 때까지 Core 연결을 끄고 연습 모드를 별도로 연다. 검증용 주문을 운영 데이터와 합치지 않는다.

이 결과는 로컬 포장 주문에 한정된다. 배달·홀·실결제·프린터·재고·주방·외부 앱·실제 AI 모델·운영 복구와 매장 실기기는 검증 범위 밖이다.
