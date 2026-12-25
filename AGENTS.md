# Kino agent entry point

Kino는 자체 POS GUI를 검증한 뒤 기존 POS를 대체하는 Restaurant OS 프로젝트다.
첫 목표는 메뉴 등록부터 주문 저장과 재조회까지다. 제품 구현은 요청받은 범위에서 시작한다.

새 개발 세션과 Orca 인계에서는 [프로젝트 문맥](docs/context/PROJECT.md)을 먼저 읽는다. 작업 재개·상태 조회 시 구현 담당은 `./kino tasks context`로 원격 기준을 확인한다. 셸이 차단된 검증 담당은 [읽기 전용 인계 절차](docs/context/HANDOFF.md)를 따른다. 인계만으로 구현·예약·병합을 시작하지 않는다.

다음 작업·계획·인계 조회에는 [작업표 관리](harness/skills/kino-project-manager/SKILL.md)를 읽는다. 담당자 작업 한 건의 실행을 요청받으면 [작업 실행](harness/skills/kino-task-runner/SKILL.md)과 [공통 절차](tasks/README.md)를 따른다. 목표 단계까지 여러 PR을 이어가거나 재개하는 요청에는 [마일스톤 실행](harness/skills/kino-milestone-runner/SKILL.md)을 사용한다. 조회만으로 착수하지 않는다.

Orca 관리자 Codex에게 기능 구현을 요청하면 [Development Orchestrator](harness/skills/kino-orchestrator/SKILL.md)로 작업 분해부터 검증과 PR 생성까지 수행한다. 조회·계획·작업표 실행은 위 절차를 유지한다. `[KINO_WORKER]` 작업자는 지정 범위만 변경하고 재위임, 커밋, 푸시, PR 생성을 하지 않는다.

## Read progressively

1. [지식 지도](docs/index.md)에서 작업에 필요한 정본만 선택한다.
2. 제품 범위 변경은 [제품 기획](docs/product.md), 설계 변경은 [아키텍처](docs/architecture/overview.md)를 먼저 읽는다.
3. [미결정 정책](docs/decisions/open-questions.md)을 임의로 확정하지 않는다.
4. 계약·DB·모듈·MCP·화면·결정 기록·검증·테스트·디버깅·매장 격리·멱등성·Adapter 작업에는 [공유 Skills](harness/skills/README.md)를 사용한다.

두 도구에서 쓰는 레포 스킬과 호출 예시는 [공유 스킬 목록](harness/skills/README.md)에 있다. 작업에 해당하는 스킬만 읽고, 외부 예제의 기본값과 KINO 규칙이 다르면 이 레포의 규칙을 적용한다. POS 화면은 화면을 보여 주기 전에 외부 스킬 `frontend-design-deslop`의 [점검표](harness/skills/vendor/samber/frontend-design-deslop/references/slop-checklist.md)를 적용한다.

## Non-negotiable boundaries

- 핵심 거래는 LLM 없이 동작한다. Agent Runtime에 운영 DB 자격 증명을 주지 않는다.
- REST와 MCP는 같은 Application Service를 호출한다.
- 모듈은 자기 데이터만 수정한다. 다른 모듈은 공개 계약으로 접근한다.
- 매장 권한, 멱등성, 트랜잭션, 감사 기록을 업무 실행 경계에서 보장한다.
- 비밀값·실매장 개인정보를 Git/평가 fixture에 넣지 않는다.
- 기존 파일 보존. 추측한 정책, 가짜 검증 결과, 제품용 빈 폴더를 만들지 않는다.

## Work and verify

- 시작: `./kino doctor`; 최초 환경 설치: `./kino bootstrap`.
- Windows는 WSL2 Ubuntu의 Linux 홈에서만 실행한다(`/mnt/c`·Git Bash 금지). 텍스트 파일은 LF. [ADR-025](docs/decisions/ADR-025-windows-practice.md)의 예외는 전용 Windows 11 x64 VM에서 검증된 소스의 연습 패키징·시험 서명과 별도 비영업 시험기에서 패키지를 실행하는 작업에만 적용한다.
- 변경 후: `./kino check`. 포맷 수정: `./kino format`. 로컬 개발 DB: `./kino db up`(Docker, 운영 DB 연결 금지).
- 계획·변경·실제 검사·남은 제한을 PR에 기록한다.
- 코드와 관련 계약/정본 문서는 같은 PR에서 갱신한다.
- TDD 필수 영역은 실패하는 테스트를 먼저 쓰고 구현한다: 금액 계산(합계·옵션·할인·부가세·반올림), 주문·주방 상태 전이, 재고 차감·복원, 매장 격리, 멱등성(중복 요청), 외부 주문 Adapter 변환, 버그 수정(재현 테스트 먼저). 화면 배치·디자인, 실험용 프로토타입, 단순 조회·설정·문서는 TDD를 강제하지 않는다. 자세한 기준은 [테스트 작성](harness/skills/test-writing/SKILL.md). `./kino check`는 코드가 있는 Core 모듈에 테스트가 하나도 없으면 실패한다.
- 검사 통과는 하네스 검증이다. 제품·DB 격리·장애 복구 검증으로 표현하지 않는다.
- 하위 AGENTS.md는 지역 규칙만 추가한다. 이 문서를 복제하지 않는다.
- 저장소에 CLAUDE.md를 만들지 않는다(Claude Code는 이 문서를 읽는다). 커밋 직전 비밀값 훅을 `--no-verify`로 우회하지 않는다.
- 병합은 사람이 명시적으로 지시한 PR만 대신한다. [현석 가상 매장 44건](tasks/release-loop.md#현석-가상-매장-44건)은 현재 실행·재개 요청에서 사용자가 해당 범위의 구현과 병합을 직접 일괄 지시하면 그 범위의 구현 PR에 한해 반복 확인 없이 처리한다. CI·독립 리뷰와 범위 검증을 유지한다. 브랜치·커밋·PR 규칙은 [Git 작업 흐름](harness/skills/git-workflow/SKILL.md).

## 역할 분담

[Orca 기본 설정](docs/development.md#orca에서-처음-연결하기)은 Codex 구현과 Claude Code 검증이다. 검증 프로필에서는 코드 수정과 셸 실행이 차단된다.

[ADR-009](docs/decisions/ADR-009-ai-roles.md)에 따라 각 개발자가 PR마다 구현 도구와 리뷰 도구를 선택한다. Codex와 Claude Code 중 하나가 구현하고 다른 하나가 리뷰한다. 현재 요청과 PR 본문의 역할을 확인하고, 도구 이름이나 작성자 계정만으로 역할을 추정하지 않는다. 두 도구 모두 작업 대상의 하위 AGENTS.md와 [공유 스킬 목록](harness/skills/README.md)에서 변경 범위에 해당하는 지침을 읽는다. 구현과 리뷰에 같은 계약·테스트 기준을 적용한다.

- **구현 담당**은 요청 범위를 확인하고 코드·테스트·문서를 작성한다. 검증 결과와 남은 제한을 PR에 정리하고 리뷰 지적을 재현해 수정한다.
- **리뷰 담당**은 PR의 대상 브랜치와 최신 커밋을 확인해 독립적으로 리뷰한다. 리뷰 중에는 파일을 수정하거나 커밋하지 않는다. 수정 후에는 새 커밋에서 기존 지적과 회귀 여부를 다시 확인한다.
- **사람**이 개별 PR 또는 [ADR-031](docs/decisions/ADR-031-virtual-store.md)의 고정 범위에 대해 병합을 결정한다. 병합 후 노션 갱신은 기존대로 Claude 담당이다. [진행 순서와 요청 예시](docs/development.md#collaboration)를 따른다.

## Code Review Rules

AI와 사람 리뷰어는 아래 기준을 적용한다. 서식·import 순서 같은 기계 검사는 `./kino check`와 CI에 맡기고 리뷰에서 지적하지 않는다. 리뷰 코멘트는 한국어로 쓴다. 모듈별 기준은 해당 폴더의 하위 AGENTS.md에 같은 제목으로 추가한다.

각 지적은 P0(긴급), P1(병합 전 처리), P2(개선), P3(제안) 중 하나로 표시한다. 같은 원인의 지적은 합치고 파일·줄, 발생 조건, 영향과 수정 방향을 적는다.

아래는 P1 이상으로 지적하고, 안전한 길을 함께 제안한다.

- 미결정 정책([open-questions](docs/decisions/open-questions.md)의 D 항목)을 코드·문서에서 조용히 확정함. → 결정 전이면 되돌리고, 결정됐으면 open-questions와 결정 기록을 같은 PR에서 갱신.
- 주문·메뉴·재고·영수증 같은 핵심 거래가 LLM이나 Agent Runtime이 있어야 동작함, 또는 Agent Runtime이 운영 DB 자격 증명을 얻음. → 결정적 코드 경로를 유지.
- REST와 MCP가 서로 다른 업무 로직을 가짐. → 둘 다 같은 Application Service를 호출.
- 다른 모듈의 데이터를 직접 쓰거나 내부 구현에 의존함. → 공개 계약을 거침.
- 업무 실행 경계에서 매장(store_id) 권한 확인, 멱등성, 트랜잭션, 감사 기록 중 하나가 빠짐. 두 매장 교차 접근을 막는 테스트가 없음.
- 외부 API·LLM 호출이나 화면 전송이 DB 트랜잭션 안에 있음.
- 비밀값·토큰·실매장 개인정보가 코드·fixture·로그·문서에 들어감.
- API·이벤트·MCP Tool 계약의 이름이나 필드를 바꾸거나 지우면서 호환 경로나 계약 리뷰가 없음.
- 승인되지 않은 MCP·플러그인을 기본 활성화하거나, 고정 버전을 풀거나, 권한 확인을 끄는 설정 변경.
- TDD 필수 영역(금액 계산, 주문·주방 상태 전이, 재고 차감·복원, 매장 격리, 멱등성, Adapter 변환)의 동작을 바꾸면서 그 동작을 검사하는 테스트를 추가·수정하지 않음, 또는 버그 수정에 재현 테스트가 없음. → 실패하는 테스트를 먼저 추가.
- PR에 실행하지 않은 검사를 통과했다고 적거나, 하네스 검사 통과를 제품·DB 격리·장애 복구 검증이라고 적음.
