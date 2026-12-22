# CLEAN-01 · 저장소 감사와 경량화 기준

**삭제 후보 1건, 통합 후보 3건, 제거할 직접 의존성 0건이다.** 삭제 후보는 구형 주문 상세 창 CSS다. 고객 검색어 변환, 문서 시작 문단, 스킬의 대기 절차 설명은 통합 후보다. 장부의 현재 주문 상세 화면과 과거 구현을 대조했다. CLEAN-02에서 같은 화면의 동작과 빌드 결과를 다시 확인하기 전까지 삭제하지 않는다. 이번 PR은 이 보고서와 인계 기록 `tasks/completed/CLEAN-01.json`만 추가한다.

[정리 계획](../../tasks/cleanup.md) · [M6 인계](../context/HANDOFF.md) · [CLEAN-01 기준 트리](https://github.com/KINO-TEAM/kino/tree/515a1ef374ea3f20440d560bfcb3ccf99b04f032)

## 비교 기준

- 기준과 이번 측정 대상은 모두 2026-12-22의 main `515a1ef374ea3f20440d560bfcb3ccf99b04f032`이다. 예약 직후 `7396dfb`와 파일 차이가 없음을 대조했다. CLEAN-04에서 CLEAN-03 병합 직후 main을 비교 SHA로 기록하고 그 사이 다른 변경을 분리한다. 아래 수치는 감축 실적이 아니다.
- [#107](https://github.com/KINO-TEAM/kino/pull/107)의 AF-02와 [#108](https://github.com/KINO-TEAM/kino/pull/108)의 계획이 순서대로 병합됐다. 연속 푸시로 취소된 [#107 병합 검사](https://github.com/KINO-TEAM/kino/actions/runs/50980075586)는 재실행해 통과했고 [#108 병합 검사](https://github.com/KINO-TEAM/kino/actions/runs/50980114402)도 통과했다. AF-02의 최종 커밋 `6fe99a0`과 기준 트리의 비서 코드·평가·fixtures·AF-02 완료 기록은 동일하다.
- 열린 PR·이슈와 원격 예약, 다른 작업 트리를 대조했다. 같은 카드의 진행 작업은 없었다. 기존 별도 작업과 미추적 자료는 조사 분모에서 제외했다. M6의 현석 담당 범위만 다루며 다른 소유자의 작업과 판단이 필요한 항목은 보류한다.
- macOS 27.3 (26C62) arm64, Apple M2 8코어, RAM 8 GiB. Node 24.19.0, pnpm 10.34.10, uv 0.13.15, 프로젝트 Python 3.12.16, 실행기 Python 3.12.2. 새 Git 작업 트리에서 `./kino bootstrap`, `./kino doctor`를 실행했다. [설치 경로](../../scripts/dev.py)는 `uv sync --locked`와 `pnpm install --frozen-lockfile --ignore-scripts`를 사용한다. 전역 다운로드·OS 캐시를 비우지 않았다.

## 추적 파일과 직접 의존성

Git blob 원본 바이트 기준이다. 심볼릭 링크는 대상 문자열만 센다. 테스트 폴더와 `.test.` 파일을 먼저 분리하고 앱·패키지의 `src` 안 Python, TS, TSX, CSS를 소스로 센다. 같은 파일을 두 번 합산하지 않는다.

| 범위                                     |    파일 |         바이트 |
| ---------------------------------------- | ------: | -------------: |
| apps/web 소스                            |      56 |        462,193 |
| apps/core-api 소스                       |      11 |         20,451 |
| apps/agent-runtime 소스                  |       5 |         25,177 |
| packages/business-core 소스              |      53 |        136,039 |
| packages/contracts 소스                  |       5 |         19,298 |
| **앱·패키지 소스 소계**                  | **130** |    **663,158** |
| 앱·패키지 테스트 및 지원 파일            |      75 |        473,688 |
| 앱·패키지 Markdown                       |       9 |         67,182 |
| 추적 생성물 openapi.json, schema.ts      |       2 |         69,604 |
| 앱·패키지 설정, HTML, public 등 나머지   |      14 |      6,492,381 |
| docs 전체 (Markdown 61개, 사례 JSON 1개) |      62 |        670,421 |
| fixtures                                 |      22 |        198,266 |
| harness (스킬·평가 포함)                 |     114 |        680,562 |
| tests                                    |      25 |        167,625 |
| tasks                                    |      40 |        147,687 |
| migrations                               |       7 |         39,926 |
| scripts                                  |       7 |         53,163 |
| 저장소 전체 (루트와 숨김 경로 포함)      | **570** | **10,003,844** |

앱·패키지 230개 중 public 5개만 6,488,028 B다. 네 PNG는 마스코트와 피자 동작에 쓰인다. 크기만 보고 삭제하거나 바꾸지 않는다. 계약 생성물은 각각 46,726 B와 22,878 B다. 빌드 dist와 설치 디렉터리는 미추적이므로 위 수치와 별도다.

| 매니페스트                            | 실행 직접 선언 | 개발·선택 그룹 | 확인한 사용 경로                                                                                                                                |
| ------------------------------------- | -------------: | -------------: | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| apps/agent-runtime/pyproject.toml     |              2 |              0 | intent.py와 assistant.py의 LangGraph 및 LangSmith 추적 차단                                                                                     |
| apps/core-api/pyproject.toml          |              4 |              0 | FastAPI, scripts/dev.py의 uvicorn 팩토리, 내부 Core·계약 패키지                                                                                 |
| packages/business-core/pyproject.toml |              4 |              0 | shared/db의 SQLAlchemy·pydantic-settings·postgresql+psycopg 드라이버, access/service/dev_auth.py의 jwt                                          |
| packages/contracts/pyproject.toml     |              1 |              0 | 계약 모델의 Pydantic                                                                                                                            |
| pyproject.toml                        |              0 |          8 + 1 | dev의 내부 패키지 4개, Alembic·httpx2·pytest·Ruff와 pos-e2e의 Playwright                                                                        |
| apps/web/package.json                 |              5 |             10 | main.tsx·App.tsx에서 SEED CSS/React, Pretendard, React·React DOM. 개발은 Vite·React 플러그인·Vitest·jsdom·Testing Library 3개·TS·React 타입 2개 |
| package.json                          |              0 |              3 | scripts/contracts.mjs의 openapi-typescript·Prettier, API 클라이언트 tsc                                                                         |

Python은 선언 20건 중 내부 6건을 제외하면 외부 14건이다. 웹 워크스페이스는 18건, 이름으로는 TypeScript의 두 선언을 합쳐 17개다. 버전이 다른 두 컴파일러를 각각 사용한다. 빌드 백엔드 `uv_build`, 패키지 관리자, 전이 의존성은 제외한다. `httpx2`는 저장소의 직접 import가 없어도 설치된 `starlette/testclient.py`가 로드한다. Playwright는 [POS 연습 검사](../../tests/pos_core_smoke.py)와 스킬에서 사용한다. 직접 의존성 제거와 잠금 변경 모두 보류한다.

## 실행 측정

CLEAN-04의 1차 비교 지표는 동일 범위의 소스·빌드 바이트와 직접 선언 수다. 경과 시간과 최대 RSS는 참고값이다. 위와 같은 Mac에서 같은 OS·도구 버전과 잠금 설치·캐시 조건을 맞춘 경우에만 시간과 메모리를 비교한다. macOS의 `time -l`은 Linux·WSL2의 GNU time과 옵션·단위가 다르다. 장비나 환경이 바뀌면 기존 시간·RSS와의 비교를 보류하거나 새 환경에서 양쪽 SHA를 모두 다시 측정해 별도 표로 남긴다.

각 명령을 따로 예열 1회 후 직렬로 3회 실행했다. 중간 재설치나 캐시 삭제, 동시 로컬 검사 없이 같은 작업 트리를 사용했다. 웹은 pnpm 프로세스 시작부터 성공 종료까지 경과 시간이다. dist를 매회 다시 읽었고 세 번 모두 JS 한 파일, CSS 한 파일이었다. 파일 크기는 압축 전 디스크 바이트다.

| 지표                   | 예열 (제외) |      1회 |      2회 |      3회 |       중앙값 |
| ---------------------- | ----------: | -------: | -------: | -------: | -----------: |
| 웹 빌드 초             |       1.768 |    0.660 |    0.587 |    0.550 |    **0.587** |
| JS B                   |      588966 |   588966 |   588966 |   588966 |   **588966** |
| CSS B                  |      589584 |   589584 |   589584 |   589584 |   **589584** |
| S0-A 전체 CLI 경과 초  |        1.95 |     0.10 |     0.11 |     0.10 |     **0.10** |
| S0-A Python 최대 RSS B |    27230208 | 19922944 | 19939328 | 20004864 | **19939328** |

JS와 CSS 합계 1,178,550 B다. Vite의 500 kB 초과 청크 경고가 기준부터 있었다. 폰트·이미지·HTML은 이 합계에서 제외한다. CLI는 Python 기동과 JSON 출력을 포함한다. macOS `/usr/bin/time -l`의 real과 maximum resident set size를 사용했다. 빌드 자식 프로세스의 동시 최대 메모리와 실제 브라우저 반응 시간은 이 방식으로 합산할 수 없어 측정하지 않았다. 짧은 실행 시간은 환경 부하에 민감하므로 원값을 함께 대조한다.

## 경로별 판단과 복구

`git ls-files`로 범위를 고정하고 `git ls-tree -rl HEAD`의 객체 ID, 경로·심볼·호출명 검색, Python 모듈 선언과 TS 내보내기, CSS 선택자와 동적 조합, 등록·테스트·빌드 진입점을 대조했다. 정적 검색에서 참조가 하나인 이름은 검토 단서로만 썼다. 모든 런타임 경로를 실행한 것은 아니다.

### CLEAN-02에서 다시 확인할 항목

- **삭제 후보 · 웹 내부 스타일** — [app.css](../../apps/web/src/shared/styles/app.css)의 `.sheet.lookup`, `.sheet.lookup .sheet__header`, `.sheet.lookup .lookup__body`와 `.lookup .receipt…` 한정 규칙이다. [#99](https://github.com/KINO-TEAM/kino/pull/99)의 `git show 0ebc834 -- apps/web/src/pos/OrderListScreen.tsx`에서 `sheet lookup edit-window`와 `lookup__body` 제거를 확인했다. 현재 [OrderListScreen](../../apps/web/src/pos/OrderListScreen.tsx)은 `section.order-inspector`를 만들고 [workspace.css](../../apps/web/src/pos/workspace.css)가 상세와 영수증을 배치한다. [main.tsx](../../apps/web/src/main.tsx)가 공통 CSS를 불러온다. 기준 dist의 CSS에서 `.sheet.lookup`은 3회, `.lookup__body`는 1회 나타났다. JS에서 `sheet lookup`과 `lookup__body`는 각각 0회, `order-inspector`와 `lookup__nav`는 각각 1회였다. 문자열 등장 횟수로 런타임 사용 여부를 확정하지 않는다. 단독 `lookup` 클래스의 동적 생성 여부와 dist·DOM을 다시 대조한 뒤에만 정리한다. **살아 있는 `.lookup__nav`, `.lookup__items`, `.lookup__info`, 공용 `.receipt` 및 혼합 선택자를 보존한다.** 같은 연습 데이터와 1280×800에서 장부 상세·이전/다음·주문 수정 후 대기창을 비교한다. 차이가 나면 해당 규칙 묶음을 복원한다.
- **유지 · 동적 이름과 개발 경로** — [ui.tsx](../../apps/web/src/shared/ui.tsx)의 `stepper--`와 크기 조합, [PizzaRig](../../apps/web/src/pos/PizzaRig.tsx)의 눈·발·팔 클래스, App·KinoDock의 캐릭터 ID별 이미지가 실제 경로다. `main.tsx`의 DEV 전용 LocalSession과 `?core` 경로도 보호한다. Vite 기본 빌드에 나타나지 않는다는 사유로 지우지 않는다. 회귀 시 CSS·자산·호출부를 함께 복구한다.
- **보류 · 설치와 배포** — 매니페스트별 근거는 위 표와 같다. Vite 개발·빌드·미리보기, [로컬 실행기](../../scripts/dev.py), [CI](../../.github/workflows/verify.yml), 생성 스크립트와 연습용 그룹을 대조했다. 별도 운영 배포 환경은 확인하지 않았다. 의존성을 바꿀 근거가 새로 나오면 소유 패키지의 직접 선언과 잠금을 함께 검증하고 관련 없는 버전 변동이 생기면 둘 다 원복한다.

### CLEAN-03에서 다시 확인할 항목

| 분류와 소유 영역         | 조사한 경로와 근거                                                                                                                                                                                                                                          | 검사와 복구 단위                                                                                                                                                                                                                            |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 통합 후보 · 웹 고객 검색 | [CustomerDialog의 parseQuery](../../apps/web/src/pos/CustomerDialog.tsx)와 [CustomerScreen의 load](../../apps/web/src/pos/CustomerScreen.tsx)가 검색어를 trim하고 숫자·공백·하이픈만 있으면 숫자로 검색한다. 검색어 변환만 내부 순수 함수로 공유할 수 있다. | 빈 입력·공백·하이픈·이름·혼합 문자를 대조한다. isNumber, 타이머, 고객 선택과 전화 수신·저장 규칙은 각 화면에 유지한다. 동일성 근거가 부족하면 보류하고 기존 두 호출부로 복구한다.                                                           |
| 통합 후보 · 문서         | [PROJECT](../context/PROJECT.md)와 [CURRENT](../context/CURRENT.md)의 비서 시작 문단이 동일하다. [실행 계획](../architecture/agent-first.md)이 순서의 정본이고 [HANDOFF](../context/HANDOFF.md)는 실행 지시를 보존한다.                                     | 두 진입점에서 정본과 인계가 계속 열리는 경우에만 반복 설명을 링크로 줄인다. 직전 문단과 링크가 복원 단위다.                                                                                                                                 |
| 통합 후보 · 공유 스킬    | [마일스톤 스킬](../../harness/skills/kino-milestone-runner/SKILL.md) 4~5단계와 [마일스톤 절차](../../tasks/milestones.md)의 병합 대기·재개 설명이 겹친다.                                                                                                   | 문서에 이미 있는 상태 설명의 반복만 참조로 대체할 수 있다. 작업표 파일은 변경하지 않는다. 명시적 병합 지시, SHA 변경 재검증, 중단·시간 만료 조건과 명령을 보존할 수 없으면 보류한다. 양쪽 링크·등록 검사를 반복하고 기존 본문으로 복구한다. |
| 보류 · 테스트            | [전화](../../apps/web/src/pos/phone/phone.test.tsx)와 [작업 화면](../../apps/web/src/pos/workspace-flow.test.tsx)의 setupStore가 같다.                                                                                                                      | 테스트 수정이 필요한 통합은 제외한다. 각 테스트의 격리와 독립 초기화를 유지한다.                                                                                                                                                            |
| 유지 · 주문 견적         | OrderScreen·OptionSheet가 [useQuote](../../apps/web/src/pos/useQuote.ts)를, OrderEditor가 [useOrderEditQuote](../../apps/web/src/pos/useOrderEditQuote.ts)를 사용한다. 후자는 원본 ID·개정과 수정 줄을 함께 검증한다.                                       | 생성과 수정의 가격·요청 키 의미가 달라 합치지 않는다. 변경 시 각각의 호출부와 훅을 복구하고 주문 수정 검사를 반복한다.                                                                                                                      |

### 네 카드에서 보호할 경로

| 소유 영역과 판단     | 호출·등록 근거                                                                                                                                                                                                                                                                                                       | 검사와 복구                                                                                                                                             |
| -------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Core·거래 유지       | [dev_api](../../scripts/dev_api.py) → [create_app](../../apps/core-api/src/core_api/main.py) → health·catalog·orders 등록. packages/business-core/src/restaurant의 access·catalog·orders·shared·workflows 및 integrations는 공개 경계와 데이터 소유권을 따른다. MCP 메뉴 대역은 별도 시험 경로다.                    | API·업무 회귀, 멱등 키·가격·매장 분리와 등록 경로를 유지한다. 변경이 섞이면 해당 변경을 분리해 되돌린다. migrations·역할 SQL·승인 이력은 손대지 않는다. |
| 계약·타입 유지       | [contracts.py](../../scripts/contracts.py)와 [contracts.mjs](../../scripts/contracts.mjs)가 Python 스키마에서 OpenAPI와 TS를 생성한다. [wire.check.ts](../../apps/web/src/shared/api/wire.check.ts)의 공개 타입 검사 별칭은 런타임 참조 없이 tsconfig의 src에 수집된다.                                              | 정본과 두 생성물, tsc와 생성 재검사를 보존한다. 차이는 생성 경로 단위로 복구하며 생성물을 수기 수정하지 않는다.                                         |
| 비서·시뮬레이터 유지 | apps/agent-runtime/src/agent_runtime의 intent·sold_out·assistant·assistant_reads, harness/evaluations, fixtures의 day_replay·pizza_replay·scenario_replay·replay_faults·store_scenarios 및 연습·seed 자료. [pytest 경로](../../pyproject.toml)와 [웹 검사 설정](../../apps/web/vite.config.ts)이 각 평가를 수집한다. | 원본·정답·합성 자료를 함께 고정한다. 회귀 시 정리 변경만 복구하고 실패한 사례와 기존 평가를 다시 대조한다.                                              |
| 문서·작업표 유지     | [지식 지도](../index.md)에서 계약·결정·검증·출시 계획을 찾는다. tasks/completed, docs/decisions, docs/verification.md, 과거 계획과 미결정·보류 근거를 유지한다.                                                                                                                                                      | 링크, tasks check와 이력 차이를 확인한다. 보류된 엔진·학습 방향은 삭제 근거가 아니다. 누락 시 출처와 본문을 함께 복구한다.                              |
| 스킬과 도구 유지     | [공유 목록](../../harness/skills/README.md), harness/tools.json, [등록 검사](../../tests/test_shared_skills.py)를 대조했다. 두 클라이언트가 각각 팀 12개·외부 5개를 같은 정본으로 연결한다. contract-change는 계약 절차, kino-api-sync는 별도 실행 검사다.                                                           | 두 클라이언트 각 17개 링크, 외부 버전·라이선스·검사 스크립트를 보존한다. 복구 시 양쪽 링크와 정본을 함께 확인한다.                                      |
| 하네스·CI 유지       | kino → scripts/dev.py의 검사·계약 생성, scripts/tasks.py의 예약, harness의 check·secret_scan·orchestrate·parallel, .githooks와 .github/workflows의 verify·claude-review는 직접 실행·이벤트 경로다.                                                                                                                   | 실행 진입점·도구 선택·리뷰 조건·비밀값 검사·CI를 바꾸지 않는다. 실패 시 원인 변경을 원복하고 최신 SHA를 재검증한다.                                     |

동일 객체도 검토했다. 일반 파일의 중복은 패키지 경계인 빈 `__init__.py` 13개와 서로 다른 외부 스킬의 동일한 LICENSE.txt 2개였다. 나머지 동일 객체는 두 클라이언트의 상대 심볼릭 링크다. 모두 유지한다.

## 회귀 기준과 재현

| 검사                            | 기준 결과                                                                                                                                                                          |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 주문 수정·주방·S0 Python 묶음   | 125건과 하위 20건 통과, DB 통합 1건 제외. 피자 5→5→4→1→0판, 외부 통지 미확인 유지                                                                                                  |
| 주문 수정 단가·주방 복구 웹     | 2개 파일 10건 통과. 원본 두 줄 ID와 23,900·24,900원을 유지하고 추가분 25,900원, 총 98,600원 확인                                                                                   |
| Mock·로컬 주문 키 웹            | 2개 파일 40건 통과. 같은 키의 생성 응답은 수정 뒤에도 최초 값, 상세는 개정 2. 유실 재시도는 최초 키로 대조                                                                         |
| AF-02                           | 84건 통과. 선택 A41·최근 A42·주방 4건 9판 사이드 1개, 매장 혼합·변경 제안·늦은 응답 거부와 한도 검사                                                                               |
| 공유 스킬·작업표·계약 생성 묶음 | 50건 통과. 두 클라이언트의 링크와 고정된 외부 스킬 포함                                                                                                                            |
| S0-A                            | 18개 대조 시각 일치. 10시 55분 0판, 저녁 6→9→10→10판, 다음 날 0시 1분 1판과 3분 0판                                                                                                |
| S0-B                            | 전체 PASS 85, FAIL 0, PENDING 43 (행 0·행동 35·단계 8). 19시 정상·중복 각 10판, 완료 지연은 19시 11판과 19시 2분 10판. 단절은 관측 10판에 수집 완전성 unknown, 수신 범위 판단 보류 |
| 고의 오답                       | 지연 시나리오 19시를 첫 불일치로 검출했다. FAIL 1, 종료 코드 1                                                                                                                     |

아래는 저장소 루트의 zsh에서 각 측정 SHA를 별도 작업 트리로 열고 잠금 설치한 뒤 실행한다. 소스·의존성 집계는 선택한 커밋에서 추적 파일과 작업 파일이 같은 상태로 실행한다. 예약 커밋은 파일이 바뀌지 않았을 때만 허용한다. Git 크기 출력에는 소계 외에도 루트·숨김 경로가 포함된다.

```sh
git status --short --branch
git rev-parse HEAD
git ls-files | wc -l
.venv/bin/python - <<'PY'
from collections import Counter
import json, subprocess, tomllib
from pathlib import Path
data = Counter()
size = Counter()
for row in subprocess.check_output(["git","ls-tree","-rl","HEAD"],text=True).splitlines():
    meta,name=row.split("\t",1)
    n=int(meta.split()[-1])
    p=Path(name)
    group=p.parts[0]
    if name.startswith(("apps/","packages/")):
        if name in {"packages/api-client/schema.ts","packages/contracts/openapi.json"}:
            group="generated"
        elif p.suffix==".md":
            group="app-doc"
        elif "tests" in p.parts or "test" in p.parts or ".test." in p.name:
            group="tests-in-apps"
        elif "src" in p.parts and p.suffix in {".py",".ts",".tsx",".css"}:
            group="src/"+p.parts[1]
        else:
            group="config+public"
    elif len(p.parts)==1:
        group="root"
    data[group]+=1
    size[group]+=n
print(data.total(),size.total())
for g in sorted(data):
    print(g,data[g],size[g])
print('src',sum(v for g,v in data.items() if g.startswith('src/')),sum(v for g,v in size.items() if g.startswith('src/')))
for file in subprocess.check_output(["git","ls-files","*pyproject.toml","*package.json"],text=True).splitlines():
    if file.endswith('.toml'):
        d=tomllib.loads(Path(file).read_text())
        print(file,len(d['project']['dependencies']),{g:len(v) for g,v in d.get('dependency-groups',{}).items()})
    else:
        d=json.loads(Path(file).read_text())
        print(file,[len(d.get(k,{})) for k in ['dependencies','devDependencies']])
PY
```

```sh
export PATH="$PWD/.tools/pnpm/node_modules/.bin:$PATH"
.venv/bin/python - <<'PY'
from pathlib import Path
import subprocess, time
# 0은 예열 기록이다. 중앙값은 1, 2, 3회만 사용한다.
for n in range(4):
    t = time.perf_counter()
    subprocess.run(["pnpm","--filter","@kino/web","build"],check=True,stdout=subprocess.DEVNULL)
    elapsed = time.perf_counter()-t
    print(n, round(elapsed,3), *(sum(f.stat().st_size for f in Path("apps/web/dist").rglob(glob)) for glob in ("*.js","*.css")),flush=True)
PY
mkdir -p .tools/clean01
# macOS 전용. time0은 예열이다. real과 RSS 각각 time1~time3의 중앙값을 쓴다.
for i in 0 1 2 3; do
  /usr/bin/time -l .venv/bin/python -m fixtures.day_replay >.tools/clean01/day.json 2>.tools/clean01/time$i
  grep -E 'real |maximum resident' .tools/clean01/time$i
done
```

회귀 명령은 측정과 분리한다. 합성 재생의 `--all`에는 개별 실행이 포함된다. 부분 검사 수를 전체 검사에 더하지 않는다.

```sh
export PATH="$PWD/.tools/pnpm/node_modules/.bin:$PATH"
.venv/bin/python -m pytest -q -m 'not integration' apps/core-api/tests/test_edit_rehearsal.py tests/test_{kitchen_projection,pizza_replay,day_replay,scenario_replay,replay_faults,store_scenarios}.py packages/business-core/tests/orders/test_pizza_replay_contract.py
.venv/bin/python -m pytest -q harness/evaluations/test_af02.py
.venv/bin/python -m pytest -q tests/test_shared_skills.py tests/test_tasks.py packages/contracts/tests/test_generated.py
pnpm --filter @kino/web exec vitest run src/pos/order-edit-prices.test.tsx tests/kitchen-recovery.test.tsx
pnpm --filter @kino/web exec vitest run src/shared/api/mock/server.test.ts src/pos/local-order.test.tsx
for f in none duplicate delay disconnect; do
  .venv/bin/python -m fixtures.scenario_replay --scenario day --fault "$f" --seed 42
done
.venv/bin/python -m fixtures.scenario_replay --all
./kino tasks check
VITEST_MAX_WORKERS=2 ./kino check
# 고의 실패 한 건은 따로 실행하고 종료 코드 1을 확인한다.
.venv/bin/python -m fixtures.scenario_replay --scenario day --fault delay --at 19:00 --seed 42 --wrong
```

전체 `./kino check`에서 Python 1,047건과 하위 20건, 웹 24개 파일 152건이 통과했다. 로컬 DB 통합 382건은 제외됐다. 첫 실행에서 생성 전 인계 파일로 연결한 상대 링크가 실패해 경로 표기로 고치고 다시 검사했다. CLEAN-04에서 수집 건수가 줄면 사라진 사례와 대체 검사부터 확인한다.

## 중단과 복구

이번 카드에서는 분류나 측정이 틀리면 보고서와 해당 인계만 정정한다. 이후 카드에서 테스트 수집 감소, 공개 인터페이스·권한·업무 동작 변경, 원인 불명의 악화가 있으면 완료를 보류한다. 병합 전에는 해당 변경만 제외하고, 병합 뒤에는 원인 PR과 복구 파일을 특정해 별도 복구 PR로 처리한다. 기존 검증 기록을 지우지 않는다.

로컬 DB·운영 서비스·실매장·실제 모델 품질과 브라우저 조작은 이번 문서 감사의 검증 범위 밖이다. CLEAN-04에서 같은 회귀와 기준을 다시 확인하기 전에는 경량화 효과나 AFT-01 착수 가능 여부를 확정하지 않는다.
