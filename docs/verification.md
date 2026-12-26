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

## 검증 범위

메뉴·주문 API와 화면의 로컬 검증은 아래 MVP-01에 기록했다. 이 결과로 운영 인증, 실시간 KDS, 장애 복구, 실제 AI 업무 실행, 실물 영수증 출력이나 실매장 동작은 검증하지 않았다. [구현 근거](project-status.md)와 [출시 계획](roadmap.md)을 함께 확인한다.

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

## 기존 POS와 병행 비교 및 수동 복귀 예행 (FIELD-01, 2026-12-20 KST)

[ADR-016](decisions/ADR-016-local-validation.md)에 따라 합성 포장·미수 주문만 사용했다. 실제 매장 관측은 0건이다. 예행 이후 확정한 [ADR-017](decisions/ADR-017-release-operations.md)의 표본·시간·복구 목표는 실측 전이다. 이 예행에는 운영 전환 기능이 없다.

### 같은 업무를 비교하는 방법 제안

같은 작업자가 동일한 가상 주문서를 기존 POS와 KINO의 분리된 연습 환경에서 각각 처리한다. 시행 순서는 번갈아 바꾼다. 기존 POS를 영업 장부로 유지하고 한 주문을 양쪽 운영 장부에 입력하지 않는다. 아래 절차는 현장 시험 전 검토할 안이다.

| 비교 업무         | 측정 시작                | 측정 종료                        | 대조 항목                                     |
| ----------------- | ------------------------ | -------------------------------- | --------------------------------------------- |
| 포장 주문 접수    | 새 주문을 연다           | 저장된 상세를 다시 확인한다      | 메뉴, 크기·도우, 수량, 주문별 금액, 미수 여부 |
| 주문 재조회       | 목록에서 검색을 시작한다 | 동일한 주문 상세가 보인다        | 매장, 영업일, 각 장부의 주문 키와 번호, 총액  |
| 응답 유실 후 확인 | 합성 응답 누락을 알린다  | 저장 여부와 장부 건수를 확인한다 | 기존 키 유지, 누락·중복, 미확인 상태          |

- 한 시행마다 공통 사례 번호와 각 장부의 주문 키를 따로 연결한다. 서로 다른 시스템의 내부 ID가 같다고 가정하지 않는다. 고객 연락처·주소·요청 원문은 기록하지 않는다.
- 경과 시간은 대기와 정정을 포함한 초 단위로 잰다. 클릭·탭·명령 키는 한 번씩, 한 필드의 연속 타이핑은 한 번으로 센다. 이미 입력한 값을 같은 업무에서 다시 입력한 횟수도 전체 입력 중 별도 표시한다.
- 먼저 건수와 주문별 내용을 대조한다. 일치한 시행에서만 KINO 값에서 기존 POS 값을 뺀다. 업무별로 짝을 맞춰 차이의 중앙값과 전체 시행 수를 제시한다. 실패·제외 건수와 이유를 별도 공개한다. 주문이 일치하고 측정값만 잘못됐으면 해당 시행을 통계에서 제외하고 비교를 계속한다. 예행에서는 음수, 정수 외 입력, 전체 입력보다 많은 재입력이 이에 해당한다. `Drill.excluded_count`는 이런 건만 세고 `Drill.log`에 이유와 측정값을 남긴다. 주문 차이까지 있으면 중단 건으로만 센다. 시간 차이로 금액 차이를 상쇄하지 않는다.

### 예행 결과와 재현

[합성 예제](../fixtures/field_rehearsal.py)는 한 매장·영업일의 포장 주문을 단순화해 비교한다. 공통 사례 번호, 매장·영업일, 단일 메뉴와 옵션, 수량, 원 단위 합계와 접수 확인만 대조한다. 실제 화면 조작, 결제 상태, 조회 지연과 복구 시간은 측정하지 않았다.

```sh
./kino check
(
  set -e
  before=$(shasum -a 256 .env.example compose.yaml)
  .venv/bin/python -B -m fixtures.field_rehearsal
  printf '%s\n' "$before" | shasum -c -
)
.venv/bin/python -m pytest -q tests/test_field_rehearsal.py
```

| 직접 넣은 예시                                               | 예상과 일치한 동작                                                                                                      |
| ------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------- |
| 양쪽 24,900원, 동일한 주문 한 건                             | 비교 유지. 임의로 넣은 31초·입력 9회·재입력 2회와 27초·7회·1회의 차이는 −4초·−2회·−1회다. 실제 성능 수치로 쓰지 않는다. |
| 같은 사례가 두 건, 또는 24,900원과 25,900원 불일치           | 각각 즉시 보류하고 두 장부의 차이와 측정값을 보존했다.                                                                  |
| 누락, 예상 밖의 주문, 접수 미확인, 옵션 변경, 다른 사례 번호 | 다섯 경우 모두 보류했다.                                                                                                |

각 예시는 독립 실행했다. 보류한 일곱 경우는 모두 모의 확인 후 기존 POS만 사용하는 상태로 끝났다. 명령행은 확인 동작을 대본대로 실행한다. [회귀 테스트](../tests/test_field_rehearsal.py)는 확인을 생략한 복귀와 중단 후 비교 재개를 거절하고, 주문별 금액 차이가 상쇄된 경우도 검출한다. 기록은 같은 프로세스에서만 유지한다.

테스트는 `open` 계열, `Path.write_text/write_bytes`, `socket.socket`, `subprocess.Popen`, `os.system` 호출을 차단하고 프로세스 환경 값이 같은지 대조했다. 별도 실행 전후 저장소의 `.env.example`과 `compose.yaml` 해시가 일치했다. 운영 설정과 장치에는 접근하지 않았다.

### 중단과 수동 복귀 절차 제안

1. 중복, 금액 차이 또는 확인 불가가 발생하면 KINO 쪽 비교와 새 입력을 멈춘다. 전환은 보류한다.
2. 담당자가 기존 POS 장부의 매장·영업일·번호와 KINO 저장 키를 대조한다. 응답 유실 시 앞의 [실패 시 대응](#실패-시-대응) 절에 따라 기존 키로 확인한다. 확인 전에는 새 키로 재접수하거나 결제·출력을 반복하지 않는다.
3. 기존 POS를 단일 접수 창구로 유지한다. 불일치 건은 별도로 남겨 중복 처리하지 않는다. 두 장부의 건수·금액·옵션 차이, 확인자, 확인 시각과 미확인 건을 기록한다.
4. 원인 수정과 같은 사례 재검사 후 별도로 재개 여부를 결정한다. 예행 성공만으로 현장 시험이나 전환을 시작하지 않는다.

### 출시 전에 남은 증거

- [실험 기록](../tasks/completed/README.md)에서 로컬 주문 저장·재조회와 모의 작업을 구분한다. [주문 변경](../tasks/completed/ORD-04.json), [정기 업무](../tasks/completed/OPS-01.json), [매장 기억](../tasks/completed/OPS-02.json)은 운영 경로 검증이 남았다.
- [외부 주문](../tasks/completed/EXT-01.json)과 [영수증](../tasks/completed/RCP-01.json)은 메모리 실험이다. 실제 연동 경로와 장치, 재시작 뒤 중복 방지, 주방·재고 정합성을 검증해야 한다.
- 현장 비교와 수동 복귀 실측, 백업 복원과 장애 시 허용 손실·복구 시간, 권한·고객정보·AI 승인 기준을 별도로 합의하고 검증해야 한다. 결제와 운영 배포는 별도 승인 대상이다.

## POS 스타일 정리 검증 (2026-12-20, macOS)

기준 커밋 `8d75a39`의 공통 스타일에서 제거한 클래스 36개를 각각 `git grep -n -F`로 웹 TS·TSX에서 찾고 동적으로 조합한 클래스와 아이콘 이름도 확인했다. 같은 이름의 데이터 필드와 속성은 있지만 삭제 대상 클래스를 렌더링하는 경로와 `help`·`cart` 아이콘 호출은 찾지 못했다.

- [메뉴판](../apps/web/src/pos/MenuBoard.tsx)은 [현재 스타일](../apps/web/src/pos/workspace.css)의 `menu-board`, `menu-bar`, `size-bar`, `menu-grid`, `menu-key`를 쓴다. 품절은 버튼의 `disabled`로 처리한다. 메뉴 관리의 `data-sold-out`은 별도다. 검색과 빈 결과에 쓰는 `menu-search`와 `board__empty`는 남겼다. 열 수 설정은 `useGridFit`에 전달되며 예전 행·열 CSS 변수를 읽는 곳은 없다.
- [주문](../apps/web/src/pos/OrderScreen.tsx)은 `ticket__pay`와 `fkeys`, [장부](../apps/web/src/pos/OrderListScreen.tsx)는 `otable__who`와 `ledger-note`를 쓴다. [상단 바](../apps/web/src/App.tsx)는 `topbar__store`와 연습 모드 메뉴를 쓴다. 동적으로 생성하는 수량 조절기 클래스도 보존했다.

Playwright로 Chrome 연습 모드에서 1280×800, 같은 시각, 동작 줄이기 조건으로 비교했다. 보통과 크게 각각 장부 → 주문 상세 → 새 주문의 R 메뉴 → 반반피자 옵션을 확인했다. 8쌍 모두 요소 위치·크기가 같았고 시계 영역을 가린 캡처의 RGB 차이는 0픽셀이었다. 주문 수정 취소와 비서 창 열기·닫기도 통과했다. 아주 큰 글자, 실기기와 실제 저장 모드는 이 비교에서 제외했다.

## DISC-01 · 마감 자료 사전 확인 (2026-12-21)

[출처 확인표와 판정 순서](contracts/closing-sources.md)에 점주 설명과 미확인 항목을 분리했다. 콜신져 주문 목록은 한 주문에 한 행이며 메뉴·옵션은 상세에 있다. 네 배달앱의 점주용 주문 내역은 독립 자료 후보다. 허용 경로, 배송지에 보이는 코드와 실제 주문번호의 관계, 마감·할인·취소 기준은 현장 확인 전이다.

- 빈 서식 두 개의 질문 10개씩과 합성 사례 11개를 수동으로 대조했다. 복제 자료와 재입력은 중단한다. 두 주문의 +400원과 −400원이 상쇄돼도 불일치는 두 건이다.
- 2026-12-20 초안의 24건에 이어 출처 가정·재입력·금액·할인·취소와 키 검증을 보강했다. 변경 전에 9건, 미확인 코드와 공백이 섞인 키 검사에서 추가로 3건의 실패를 확인했다. Claude 리뷰 후 중단·보류와 사유 구분에서 14건, 할인 부담·취소일의 대칭 사례에서 3건, 분 미만 마감 시각에서 2건의 실패를 재현하고 수정했다.
- `.venv/bin/python -m pytest -q fixtures/closing/test_discovery.py` 66건 통과. 네 채널에서 같은 주문을 재전송해도 메모리 대역을 한 번만 호출했다. 범위 밖 매장이 같은 채널·외부 주문 ID로 조회하거나 수신하면 거부됐다. 두 매장에 같은 외부 주문을 독립 저장한 검사는 아니다. 마감 직전과 정각을 구분하고, 공통 키가 없을 때도 할인 부담·취소 귀속·영업일·금액 기준이 다르면 합계 비교를 보류했다.
- `.venv/bin/python -m pytest -q fixtures/closing/test_discovery.py packages/business-core/tests/integrations/test_inbox.py packages/business-core/tests/orders/test_business_date.py` 100건 통과.
- #96 병합 커밋 `dd17190`을 반영한 뒤 `.venv/bin/python -m pytest --collect-only -q -m 'not integration'`으로 비교했다. 수정 전 815건에는 예행이 빠져 있었다. [pytest 설정](../pyproject.toml)에 `fixtures/closing`을 추가한 뒤 881건이 수집됐다. 테스트 ID별 개수를 비교해 기존 목록이 유지되고 개별 수집한 예행 66건이 한 번씩 추가된 것을 확인했다. [PR #89](https://github.com/KINO-TEAM/kino/pull/89)의 최신 커밋과 검사 링크에서 CI 결과를 확인한다.
- 변경 후 로컬 기본 `./kino check`에서 Python 881건과 하위 사례 20건, 웹 131건이 통과했다. 로컬에서 제외된 PostgreSQL 통합 검사 382건은 CI의 database 작업으로 확인한다.
- 이전 검사 이력 — 설정 변경 전 로컬 기본 `./kino check` 두 차례에서 웹 `review-fixes.test.tsx`의 접수 중 버튼 검사가 실패했다. 같은 웹 코드의 main(`1c05147`) 사본에서 웹 단독 검사 2회와 PR의 `VITEST_MAX_WORKERS=2 ./kino check`는 통과했다. 당시 실패 원인은 미확인이다.

### SOURCE-01 현장 확인 대기

DISC-01의 마감 대조에서는 실제 플랫폼 접근·자료 수집·현장 관측이 0건이었다. 콜신져와 각 상대 자료의 독립성, 허용 경로, 사용 권한·형식·최소 필드 승인 근거는 모두 미확인이다. EXT-03 조사 결과와 두 자료의 비식별 근거 검토 전에는 SOURCE-01의 D01·D09 보류를 유지한다. 원문이나 개인 식별 정보는 기록하지 않는다. 실제 비교 가능성, 운영 DB 격리, 마감 소요 시간과 현장 효과는 미검증이다.

## AFT-01 비동기 합성 조회 (2026-12-22)

[실행 방법과 실패 재현·분모·복구](architecture/aft-01-offline.md). 신규 계약·경합 85건과 기존 AF-02 84건을 통과했다. 실제 POS와 모델 품질, 운영 DB 격리 및 S0 비교는 미검증이다.

## AF-03 가상 매장 평가 (2026-12-22)

[세 경로의 재현 절차·분모와 개선안](architecture/af-03-replay.md). 같은 47건에서 AF-02는 36건 충족·11건 한계, AFT-01은 46건 충족·1건 한계였다. 기존 분기는 2건만 비교했다. 대상은 두 비서 모두 6/6, 관측 수량과 범위는 각각 17/27과 27/27이었다. 쓰기 도구는 미등록이며 강제 주입한 취소 제안이 거부됐다. 실제 쓰기는 구조상 0건이다. 합성 원본 변경은 관측되지 않았고 실제 매장 격리와 쓰기 권한은 미검증이다. 번호만 주어진 질문은 두 비서 모두 날짜를 확인하지 못했다. AF-02는 창 변경·권한 회수 때 가상 경과를 각각 5ms 짧게 보고했다. 기존 분기와 대조군을 보존하고 날짜 확인을 우선 비교할 후보로 남긴다. 실제 모델·응답 속도·영업 효과는 미평가다.

## 매장 PC에서 배달앱 모의 주문 관측 (2026-12-25)

[접수 전후 포트별 관측과 후속 검증](contracts/delivery-observations.md)에서 배민과 요기요 모의 주문 각 1건을 비교했다. 쿠팡이츠와 땡겨요는 프린터 설정만 확인했다. 매장 진단 결과는 EXT-01의 합성 검증이나 SOURCE-01의 마감 자료 확인 실적에 합산하지 않는다.

## EXT-03 · 배달앱 네 곳의 연동 경로 조사

[채널별 근거와 재개 조건](contracts/delivery-routes.md)을 확인한다. 네 채널의 KINO 자동 수신과 조리완료 전송은 모두 보류다. 이번 조사에서 플랫폼 계정 접속, 주문·장치 자료 수집과 외부 전송은 0건이다.

```sh
.venv/bin/python -m pytest -q packages/business-core/tests/integrations/test_inbox.py tests/test_mvp_fixtures.py::test_four_inboxes_isolate_scope_and_deduplicate
```

합성 수신함 24건 통과. 교차 매장 차단, 중복·충돌, 응답 유실 후 같은 작업 대조와 동시 요청을 검증했다. 플랫폼이 실제로 같은 키와 순서를 보장하는지, 재시작 이후에도 중복이 방지되는지는 검증 대상에 포함되지 않았다.

## FIELD-02 합성 마감 시연과 현장 시험 보류

2026-12-26 기준 **현장 시험 보류**. DISC-01의 [기준 장부](../fixtures/closing/pos-ledger.csv)와 [상대 자료](../fixtures/closing/independent-source.csv)는 각각 10항목 모두 결과·근거가 비어 있다. 생성 주체의 독립성, 허용된 열람 경로, 재입력 필요 여부를 확인하지 못했다. 실매장 관찰과 수동 마감 실측은 0건이다. 기존 마감을 유지하고 SOURCE-01·BETA-01의 보류를 해제하지 않는다.

[합성 표본](../fixtures/closing/field.py)은 같은 매장·영업일에 두 주문의 금액 24,900원과 25,300원을 서로 뒤바꾼다. 두 합계는 50,200원, 총차액은 0원이다. 실제 확인표와 별도로 합성 자료에만 DISC-01의 독립성·허용·재입력 없음 조건을 주입했다. CLOSE-01 계약과 CLOSE-02 비교를 거쳐 +400원과 −400원을 각각 확인했다. [HTTP 시험](../tests/test_closing_rehearsal.py)은 같은 표본으로 CLOSE-03을 호출하며 매장 소속 조회만 대역이다. POS-03은 연습용 Mock을 사용하므로 실제 서버와 화면 사이의 통합 실측은 아니다.

| 같은 두 주문에 대한 자동 조작 1회 | 구간                                                      |  경과 | 금액 입력 | 누락 | 오판 |
| --------------------------------- | --------------------------------------------------------- | ----: | --------: | ---: | ---: |
| 수동 대조 절차 모사               | 표가 준비된 뒤 두 차액을 계산해 각 칸에 기입하고 읽기까지 |  69ms |         2 |    0 |    0 |
| 연습 POS                          | 예제 버튼 준비 후 비교 클릭부터 상세 두 줄을 읽기까지     | 486ms |         0 |    0 |    0 |

[로컬 Chrome 시연](../tests/closing_smoke.py)에서 같은 두 키와 부호를 확인했다. 표의 수동 절차는 스크립트가 뺄셈과 입력을 수행한다. 화면 전환과 Mock 지연은 POS 구간에만 들어간다. 자료 확보·정제 시간은 양쪽에서 제외했다. POS 자동 조작이 더 오래 걸렸고 사람의 시간 단축 근거는 없다. 누락·오판은 고정된 두 키와 차액의 회귀 검사 결과일 뿐 사람의 오류율이나 현장 성과를 추정할 수 없다. 별도로 두 합계를 직접 입력하면 입력 2회에 +400원·원인 미확인만 보이고 주문별 근거를 열 수 없다. 창을 닫고 기존 매출 화면으로 복귀했다.

독립성·사용 승인 미확인 시 주문별 대조를 보류한다. 복제 자료·재입력 필요·권한 거부가 확인되면 중단한다. 수집·입력 부담이 늘거나 수작업보다 불편하면 기존 방식으로 복귀하고 범위를 재검토한다. 향후 허용된 두 자료와 공통 키를 확보한 뒤 수집부터 차이 확인까지 같은 구간에서 사람의 실제 시간·입력·누락·오판을 별도 측정해야 한다.

재현은 저장소 루트에서 두 터미널로 진행한다. 시간은 환경마다 달라진다.

```sh
(cd apps/web && node_modules/.bin/vite --host 127.0.0.1 --port 5291 --strictPort)
# 다른 터미널
.venv/bin/python -m pytest tests/test_closing_rehearsal.py -q
PYTHONPATH=. .tools/uv/bin/uv run --locked --isolated --group pos-e2e python tests/closing_smoke.py
```

## DATA-01 · 주문 개정과 원장 재접속·롤백

[저장 설계](architecture/domain-storage.md)의 사전 검증이다. 최초 주문은 실제 Core 주문 서비스와 현재 마이그레이션을 쓴다. 수정·수금·변경 사건만 [시험 스키마](../tests/fixtures/domain-db/replay.sql)에서 재생한다. 운영 API, 공유 DDL, 워커, 실제 결제는 바뀌지 않는다.

### 재현

저장소 루트에서 `./kino bootstrap`과 `./kino doctor`를 마친 뒤 로컬 Docker와 PostgreSQL 17 이미지를 사용한다. 실매장 연결 정보와 외부 대상 설정을 주입하지 않는다.

```sh
.venv/bin/python -m pytest -q tests/experiments/db/test_isolation.py
.venv/bin/python tests/experiments/db/run.py
.venv/bin/python tests/experiments/db/run.py --fail-after-start
```

세 번째 명령은 역할을 만든 직후 의도적으로 실패한다. 종료 코드 1과 `injected failure`, 같은 실행 ID의 `run`과 `cleaned`를 확인한다. 종료 코드만으로 회수 성공을 판단하지 않는다. [실행기](../tests/experiments/db/run.py)는 외부 DB 설정과 원격 Docker 주소를 거부한다. 로컬 소켓에서 새 컨테이너를 만들고 임의의 루프백 포트와 512 MiB 한도의 메모리 데이터 디렉터리만 사용한다. 기존 컨테이너를 이름으로 인수하지 않는다. 종료 시 컨테이너 ID와 이번 실행의 라벨을 대조하고 해당 컨테이너만 제거한다. SIGINT·SIGTERM·SIGHUP을 받으면 실행 중인 Docker 명령이 돌아오는 시점에 초기화를 중단하거나 재생 프로세스를 종료하고 회수한다. SIGKILL이나 Docker 장애로 회수 기록이 없으면 `docker ps -a --no-trunc --filter label=kino.data01`로 잔여 자원을 확인한다. 실행이 종료됐고 `docker inspect "$CID"`의 전체 ID와 kino.data01 라벨이 해당 실행 기록과 일치할 때만 `docker rm -fv "$CID"`로 회수한다. 구분할 수 없으면 삭제하지 않고 보고한다. 재실행은 항상 새 컨테이너에서 시작한다. 기존 스키마를 인수하거나 다른 DB에서 지우지 않는다. 저장소 통합 시험은 전용 Compose 프로젝트에서 `./kino db test`가 매번 kino_test를 새로 만든다. 시험용 data01 스키마가 잠시 보이므로 이 DB에서는 병렬 실행 없이 순차 검증한다.

### 확인한 결과

- [보호 검사](../tests/experiments/db/test_isolation.py) 16건 통과. 기존 접속 설정과 다른 실행의 컨테이너 식별자를 거부했다.
- [별도 재생](../tests/db01/test_data01.py) 13건 통과. 접수 당시 20,900원인 피자 두 판을 한 판으로 줄였다. 메뉴 가격이 25,000원으로 바뀌어도 새 연결에서 최초 응답은 41,800원, 현재 주문은 20,900원, 수금 기록은 5,000원이었다. 같은 주문번호를 발급한 두 매장에서 상대 매장의 주문 UUID로 조회한 결과는 비어 있었다.
- 주문별 트랜잭션 자문 잠금으로 서로 다른 연결 두 개가 같은 개정을 동시에 수정했을 때 새 개정과 변경 사건은 각각 한 건이었다. 이전 개정의 수금과 타 매장 쓰기를 거부했다. 음수 금액으로 제약 위반을 일으켰을 때 미커밋 자료는 다른 연결에 보이지 않았고 롤백 후 변경·수금·변경 사건이 남지 않았다.
- 같은 키로 5,000원 수금 요청을 다시 보내도 합계는 5,000원이었다. 매장·행위자·작업별 요청 키를 보존해 재접속 후에도 수정과 수금의 최초 결과를 재생한다. 동일 키에 다른 수량·금액은 거부하고 별개 키로 같은 금액을 수금하면 두 건으로 기록한다.
- 정상 실행, 실패 주입, 초기화 중 SIGTERM·SIGHUP과 시험 중 SIGINT를 각각 보낸 뒤 컨테이너 회수를 확인했다. 별도 Compose 프로젝트에서 `./kino db test` 398건 통과. 새 시험의 연결 풀을 분리한 뒤 기존 연결 재사용 검사 두 건도 통과했다.

실제 네트워크 장애는 일으키지 않았다. 저장 응답을 잃었다고 가정하고 연결을 교체해 접수·수정·수금 요청을 각각 다시 보냈다. 개정 1은 원주문을 참조해 수정 없이 수금한다. 개정 2부터는 변경 이력도 참조한다. 매장·행위자·작업별 요청 키를 주문보다 먼저 잠근다. 동일 키가 처리 중이면 같은 주문과 다른 주문 모두 즉시 충돌로 처리한다. 시험은 KeyInProgress 예외까지 확인하며 HTTP 409 응답 자체는 확인하지 않는다.

[미결 D02](decisions/open-questions.md)의 운영 정책과 구분해 단일 메뉴의 미수금 주문에 대한 양수 수량 감소만 시험했다. 수금 후 수정, 수량 0·유지·증가, 합계 초과 수금을 시험에서 거부했다. 부분 취소 정책, 운영 수금 저장소, 외부 전송과 장애 복구 시간은 여기서 판정하지 않는다.

## RELAY-01 · 전달 방식 비교

### 후보 실행 전 기준

DATA-01에서 합성한 한 매장의 주문 변경 24건을 주방과 장부 순서로 각각 처리한다. 다른 매장 한 건을 섞어 접근 차단을 확인한다. 2026-12-26 로컬 Docker PostgreSQL 17.12에서 직접 조회의 첫 실행을 기록했다. 등록 직전부터 소비자별 효과 커밋까지 단일 프로세스 단조 시계로 잰 p95는 주방 69.57ms, 장부 128.45ms였다. 개별 작업 p95는 각각 3.73ms, 2.65ms였다. 순차 처리라 장부에는 주방 대기가 포함된다.

같은 실행의 직접 조회 대비 소비자별 배치 p95 증가 상한을 큐 250ms, 계측 추가 50ms로 정한다. 48개 전달에 작업당 추가 DB 왕복 약 5ms, 백그라운드 계측은 작업당 약 1ms까지 보는 실험 예산이다. 두 가지를 함께 켜면 각각의 단독 경로와 대조한다. 워커 DB 연결 상한은 직접 1개, 큐 4개다. 업무 연결 한 개와 큐 풀 최대 세 개로 제한한다. 준비용 연결은 제외한다. 중복·미복구·타 매장 처리·만료된 임대의 덮어쓰기·응답 불명 재발송은 한 건도 허용하지 않는다. 이 조건은 운영 SLA가 아니다.

### 재현 방법과 시험 경계

저장소 루트에서 `./kino bootstrap`, `./kino doctor`를 마친 뒤 로컬 Docker로 실행한다. 외부 DB나 원격 Docker 설정을 주입하지 않는다. 독립 의존성은 [시험 전용 고정 목록](../tests/experiments/relay/uv.lock)만 사용한다. 다음은 macOS와 Linux용 명령이다.

```sh
.tools/uv/bin/uv sync --locked --project tests/experiments/relay --python "$PWD/.venv/bin/python"
.venv/bin/python -m tests.experiments.relay.run
for n in 1 2 3; do
  .venv/bin/python -m tests.experiments.relay.run --compare || exit 1
done
```

- [실행기](../tests/experiments/relay/run.py)는 DATA-01 컨테이너와 실제 Core 접수를 사용한다. 매 실행마다 새로 만든 주문 개정 24건을 모든 경로가 공유한다. 시험별 전달과 효과는 trial로 분리한다. 자식은 루프백의 일회용 kino_app만 사용한다. 준비용 계정은 전달하지 않는다. 매장 문맥이 없으면 원본 조회는 비어 있고 다른 매장 사건은 입력 단계와 DB에서 차단한다.
- [등록과 적용](../tests/experiments/relay/delivery.py)은 임대 선점과 효과 적용을 별도 거래로 나눈다. 유효한 임대만 처리 완료와 효과를 함께 커밋한다. [큐 경로](../tests/experiments/relay/queueing.py)는 소비자와 사건 참조만 전달한다. 작업 등록과 전달 행은 같은 psycopg 연결의 한 거래다. 큐 스키마 생성 권한은 일회용 DB의 relay_queue에만 있다. 운영 워커 권한은 D13 검토가 필요하다.
- [강제 종료](../tests/experiments/relay/faults.py)는 등록 직전, 첫 등록 직후 커밋 전, 등록 거래 커밋 직후, 주방 효과 커밋 직후 확인 전에 각각 자식 프로세스만 종료한다. 앞의 두 경우는 0건으로 돌아오고 세 번째는 전달 48건이 남는다. 네 번째는 주방 효과 1건이 남는다. 부모가 종료를 확인한 시험에서만 하트비트 기준을 0초로 두고 중단된 내부 작업 한 건을 재개한다. 외부 발송 작업은 큐에서 재시도하지 않는다.
- 주방 한 건을 점유한 상태에서 장부 24건을 먼저 마쳤다. 만료 시각을 과거로 옮겨 임대 한 건을 회수했다. 이전 임대의 쓰기를 회수 전후와 완료 뒤 모두 거절했다. 1초 예약은 기한 전 효과 0건과 기한 뒤 두 소비자 합계 48건을 확인했다. 실제 배달앱과 주방 기기는 사용하지 않았다.
- [응답 유실](../tests/experiments/relay/response.py)은 두 전달 방식 공통인 SIM-13 Dispatcher를 따로 검증한다. 접수 뒤 응답이 사라지고 대조도 실패하면 격리한다. 새 연결에서 승인된 재조회로 늦은 성공을 확인했다. 이전 상태로 덮어쓰지 못했고 로컬 수신 대역의 호출은 한 번이었다. 수신처와 운영 감사 저장소는 구현 범위 밖이다.
- [계측](../tests/experiments/relay/traces.py)은 전역 설정 없이 로컬 내보내기 대역만 쓴다. 정상 시 소비자명만 담긴 작업 span 50개를 확인했다. 중복 확인 2회가 포함된다. 장애 시 내보내기를 막고 버퍼 4개를 포화시켰다. 대역에 도착한 span은 5개였다. 최초 측정은 별도 Core 프로세스여서 수집기가 주문에 미치는 영향을 판정할 수 없었다. 후속 시험은 아래처럼 보강했다. 실제 API 서버의 처리 지연과 실제 OTLP 서버는 측정하지 않았다.

### 비교 결과와 채택 의견

후보 실행 전 커밋 `74f4b34`의 기준을 유지했다. 한 실행에서 직접 조회, 큐, 직접 조회와 계측, 큐와 계측 순서로 돌렸다. 아래는 각 실행의 배치 p95를 ms로 표시한다. 셀 안의 순서는 주방 / 장부다. 초기 커밋 `dc7aa64`의 측정이며 비교 직전 기준선 실행은 표에서 제외했다. 별도 워밍업 단계는 없었다.

| 경로                          | 1회             | 2회             | 3회             |
| ----------------------------- | --------------- | --------------- | --------------- |
| 직접 조회                     | 63.55 / 126.67  | 68.89 / 132.28  | 71.12 / 129.53  |
| Procrastinate                 | 143.70 / 247.62 | 127.84 / 226.00 | 139.62 / 252.10 |
| 직접 조회 + OpenTelemetry     | 63.76 / 122.57  | 61.77 / 117.96  | 69.45 / 131.08  |
| Procrastinate + OpenTelemetry | 143.34 / 247.73 | 199.48 / 289.87 | 147.26 / 264.58 |
| 큐 + 수집기 장애              | 146.82 / 256.26 | 177.14 / 291.82 | 150.68 / 270.07 |

- 복구 확인 시작부터 장부 완료 / 양쪽 대조 종료까지 직접 조회는 75.81 / 148.80, 75.51 / 146.05, 74.01 / 144.18ms였다. 큐는 218.55 / 345.21, 115.32 / 244.04, 119.59 / 234.87ms였다. 프로세스 재시작 시간과 실제 장애 발견 시간은 제외했다. 효과 중복·누락·다른 매장 처리·만료 임대 덮어쓰기·응답 유실 후 재발송은 모두 0건이었다. 워커 측정 종료 시 연결은 직접 1개, 큐 2개였다. 순간 최댓값은 풀 설정으로 제한했고 별도로 표본화하지 않았다.
- **직접 조회를 기준으로 유지한다.** 큐 단독의 추가 지연은 최대 122.57ms로 예산 안이었다. 기한 예약과 등록 원자성은 EVENT-01에서 재검증할 가치가 있다. 직접 조회에 계측만 켰을 때도 예산 안이었다. 큐와 계측을 함께 켠 2회차에는 큐 단독 대비 주방 71.64ms, 장부 63.87ms가 늘어 한도를 넘었다. 같은 회차의 수집기 장애 시 주방 +49.30ms, 장부 +65.82ms로 장부가 한도를 넘었다. **조합 채택은 보류한다.** 세 번의 소규모 순차 시험으로 원인을 계측 자체로 단정할 수 없다. 다음에는 실행 순서를 교차하고 부하별로 재측정한다. 성능 예산은 표로 판정한다. 명령의 성공은 정합성과 회수 검사 통과를 뜻한다.
- [Procrastinate](https://procrastinate.readthedocs.io/en/main/howto/production/external_connection.html) 3.12.0은 MIT, [OpenTelemetry SDK](https://opentelemetry-python.readthedocs.io/en/latest/sdk/trace.export.html) 1.46.2는 Apache-2.0, psycopg와 binary 3.3.10, psycopg-pool 3.3.4는 LGPL-3.0-only다. 설치한 배포본 메타데이터 기준이다. 제품 의존성과 운영 설정은 그대로다. 비교를 끄면 기본 명령이 직접 조회만 실행한다. 회수 기록이 없을 때는 위 DATA-01 절차를 따른다.

### 리뷰 후 혼합 큐와 주문 저장 재검증

같은 명령으로 세 번 더 실행했다. 기존 별도 프로세스 시험과 섞지 않는다.

- 같은 주방 큐에 타 매장 사건 1건과 대상 매장 사건 24건을 넣었다. 타 매장에 실제 전달 행을 미리 만들어 두었다. 큐 작업에서 문맥이 없거나 대상 매장 문맥만 있으면 상대 행이 보이지 않았다. 업무 허용 목록을 검사하기 전에도 UPDATE 영향 행은 0건이었다. 타 매장에서 다시 읽은 시도 횟수도 0이었다. 세 번 모두 대상 매장 주방 효과만 24건이었다. 앱 역할 DDL과 부모의 강제 종료 확인 절차는 시험 전용이다.
- 실험 환경에 로컬 Core를 연결했다. 이번에는 같은 프로세스에서 수집기를 막고 동일한 SDK의 활성 span 안에서 Core 접수와 멱등 재요청을 실행했다. 세 번 모두 내보내기 차단을 풀기 전에 저장과 최초 결과 재생이 성공했고 처리 결과와 회수도 일치했다. HTTP 서버, 운영 권한과 실제 수집기 연동은 미검증이다.

| 경로                          | 1회             | 2회             | 3회             |
| ----------------------------- | --------------- | --------------- | --------------- |
| 직접 조회                     | 172.83 / 343.79 | 66.71 / 129.62  | 89.16 / 171.67  |
| Procrastinate                 | 186.22 / 328.46 | 127.96 / 225.59 | 137.29 / 255.76 |
| 직접 조회 + OpenTelemetry     | 75.79 / 136.64  | 61.35 / 109.15  | 68.32 / 131.79  |
| Procrastinate + OpenTelemetry | 308.52 / 452.06 | 144.73 / 238.34 | 146.41 / 257.68 |
| 큐 + 수집기 장애              | 155.07 / 263.10 | 159.83 / 264.12 | 141.82 / 252.41 |

장부 완료 / 양쪽 대조 종료까지 직접 조회는 84.40 / 165.74, 88.40 / 167.83, 71.80 / 141.36ms였다. 큐는 300.15 / 469.42, 118.50 / 234.67, 114.34 / 231.47ms였다. 1회차 큐와 계측 조합이 큐 단독보다 주방 122.30ms, 장부 123.60ms 더 걸렸다. 여전히 변동이 커 조합 채택 보류 의견을 유지한다. 실험 종료 코드는 지연 예산 초과를 강제하지 않는다.

## TICKET-01 · 마지막 판 투입과 준비 통지 비교

저장소 루트에서 `./kino bootstrap`, `./kino doctor`를 마치고 Docker를 켠다. DATA-01의 외부 연결 거부와 실행별 회수 절차를 그대로 쓴다. 루트 검사와 별도로 다음 두 명령을 실행한다.

```sh
.tools/uv/bin/uv sync --locked --project tests/experiments/ticket --python "$PWD/.venv/bin/python"
tests/experiments/ticket/.venv/bin/python -m tests.experiments.ticket.run
```

[입력과 기대 결과](../tests/experiments/ticket/run.py)는 18시부터의 합성 초를 쓴다. [전이 비교](../tests/experiments/ticket/adapter.py)는 같은 기존 티켓과 사건으로 SIM-15 내부 함수와 python-statemachine 3.2.2(MIT) 경로를 각각 실행한다. 비교 어댑터만 비공개 함수에 의존한다. 두 경로가 입력과 결과 자료형을 공유하므로 동일한 설계 오류까지 찾지는 못한다. 다음 티켓 전체와 거절 코드를 비교하고 불일치 시 쓰기 전에 중단한다. 주방 완료 뒤에도 알림 대조가 필요해 알림 분기는 주방 종료 상태 밖에서 처리한다. 전이 함수는 DB와 채널을 호출하지 않는다.

[시험 원장](../tests/experiments/ticket/ledger.py)은 매 사건마다 새 연결을 쓴다. 같은 주문을 잠그고 주문 개정·세대·목적지·연장 키를 공통 검사한다. 이 경계에서 끝나는 요청은 전이 비교 횟수에서 제외한다. 합의된 시도 횟수 변화로 최초 준비 의도만 같은 거래에 쓴다. 매장·주문·회차 1·ready가 유일 키다. 주문과 회차는 합성값이고 연장 키는 한 행위자를 가정한다. 새 Python 프로세스에서도 개정, 티켓 버전, 세대, 실측, 시도 수, 결과, 의도 수를 다시 읽는다.

| 사례 | 결과                                                                                                                                                                                                                                                |
| ---- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| K1   | 두 판의 마지막 투입 후 5분에 120초 연장했다. 같은 키 재생 시 기한은 480초 그대로였다. 360초의 이전 작업과 480초의 늦은 작업은 모두 무효였다. 420초 직원 완료 전후 새 프로세스에서 버전 4 → 5, 세대 2 → 3, 실측 없음 → 420초, 의도 0 → 1을 확인했다. |
| K2   | 만료 직후 실측은 비어 있었다. 뒤늦은 직원 완료만 기록하고 재통지하지 않았다. 독립 연결로 만료 두 건과 만료·직원 완료를 경합시켰다. 타이머가 먼저 잠그면 직원 입력을 최신 버전으로 다시 제출했다. 최종 의도와 시도는 각각 한 건이었다.               |
| K3   | 확정 실패는 총 네 번에서 멈췄다. 응답 유실 뒤 확인 성공이나 대조 불가 모두 재발송이 없었다. 목적지 변경은 검토 대상으로 고정하고, 이후 직원 실측은 허용했다. 조리 완료 뒤 확정 실패 재시도도 확인했다.                                              |
| 기타 | 피자 없는 주문은 투입 없이 직원 완료가 가능했다. 과거 시각·버전·다른 주문 개정은 거절했다. 대기 중 취소와 투입 뒤 상위 주문 변경·취소에 의해 무효화된 예약에서는 의도가 생기지 않았다.                                                              |

최종 세 번 실행해 거절 포함 85·83·85번의 전이 비교가 모두 일치했다. 잠금 획득 순서에 따라 이전 세대 거부와 직원 재제출 횟수가 달라진다. 처음에는 목적지 검토와 주문 취소를 한 상태로 처리해 실측도 막혔다. 두 조건을 분리했다. 리뷰에서 지적한 오래된 목적지 변경이 재시도를 차단하는 문제도 재현했다. 유효한 전이에서만 변경 검토를 기록하도록 고쳤고, 오래된 요청과 기한 전 요청을 거부한 뒤 정상 재시도가 성공했다. 다른 매장의 조회·갱신·삽입도 거절했다. 매번 같은 실행 ID의 회수를 확인했다.

**기존 순수 함수를 유지한다.** 합성 사례에서 판단 차이는 없었고, 상태 머신을 써도 세대와 재시도·실측·목적지 검사는 따로 필요했다. 비교 환경만 제거하면 원래 동작이 유지된다. 전용 시험 스키마에서 의도 생성까지 검증했다. 실제 예약 실행, 플랫폼 발송, 운영 마이그레이션, 장애 복구 시간과 취소 정책은 검증하지 않았다.

## FACT-01 · 소비자 검토 전 합성 조회

[화면별 예시](contracts/domain-context.md#fact-01-소비자-검토용-예시)와 [로컬 조립 함수](../packages/business-core/src/restaurant/workflows/fact_preview.py)는 라우터·Host에 등록하지 않았다. 기존 WIRE·SIX v1과 생성물은 유지한다.

```sh
.venv/bin/python -m pytest -q packages/business-core/tests/workflows/test_fact_preview.py
.tools/uv/bin/uv run --locked python scripts/contracts.py --check
git diff --exit-code origin/main -- packages/contracts packages/api-client
```

14건 통과. 선택 주문과 최신 접수, 만료된 참조, 권한 철회, 교차 매장, 혼합 권한 거부, 원천 개정 충돌 시 한 번 재조회와 미확인 처리, 직원 실측 누락, 금액·일시·응답 대상 변조를 확인했다. 처음에는 늦은 응답의 요청 ID만 맞으면 다른 주문 결과도 적용 가능했다. 주문·개정·요청 영역과 기준점 유효성까지 다시 확인해 거부했다.

신뢰된 호출부가 세션과 유효 권한, 선택, 기준점, 일관된 읽기 자료를 제공한다는 가정이다. 기준점 발급 전 모호한 질문은 Host에서 확인한다. 실제 인증, 화면 적용, 운영 DB, HTTP 상태, 생성 타입과 소비자 호환성은 미검증이다. 성근의 소비자 검토 전 공유 모델 변경과 완료 처리를 보류한다.
