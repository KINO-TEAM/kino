# Shared skills

도구별 자동 검색에 의존하지 않는다. AGENTS.md와 이 목록으로 필요한 파일을 읽는다. 로컬 개인 Skills와 충돌하면 프로젝트의 승인된 범위를 우선한다.

## 두 도구에서 바로 쓰는 스킬

레포 루트에서 새 세션을 열면 아래 스킬을 사용할 수 있다. Codex는 `.agents/skills/`, Claude Code는 `.claude/skills/`의 상대 심볼릭 링크로 같은 원본을 읽는다. 전역 복사나 별도 플러그인 등록은 필요 없다. macOS, Linux, WSL2의 Linux 파일 시스템에서 사용한다. 자동 검색이 없는 환경은 아래 원본 경로를 직접 지정한다.

| 할 일                                 | Codex                     | Claude Code               | 원본                                           |
| ------------------------------------- | ------------------------- | ------------------------- | ---------------------------------------------- |
| 미사용 코드·문서·스킬 진단과 정리     | `$kino-cleanup`           | `/kino-cleanup`           | [저장소 정리](kino-cleanup/SKILL.md)           |
| 기능 요청부터 검증·PR까지             | `$kino-orchestrator`      | `/kino-orchestrator`      | [관리자](kino-orchestrator/SKILL.md)           |
| 다음 작업·막힘·진행 현황              | `$kino-project-manager`   | `/kino-project-manager`   | [작업표](kino-project-manager/SKILL.md)        |
| 마일스톤별 연속 실행·재개             | `$kino-milestone-runner`  | `/kino-milestone-runner`  | [단계 실행](kino-milestone-runner/SKILL.md)    |
| 작업 하나 예약·구현·PR 인계           | `$kino-task-runner`       | `/kino-task-runner`       | [실행](kino-task-runner/SKILL.md)              |
| 기능 범위·PR 순서                     | `$kino-feature-plan`      | `/kino-feature-plan`      | [계획](kino-feature-plan/SKILL.md)             |
| 주문 생성 계약과 클라이언트·Mock 비교 | `$kino-api-sync`          | `/kino-api-sync`          | [계약 대조](kino-api-sync/SKILL.md)            |
| DB 변경·Alembic 복구 확인             | `$kino-db-migration`      | `/kino-db-migration`      | [마이그레이션](kino-db-migration/SKILL.md)     |
| 연습 주문과 비서 창 검증              | `$kino-pos-e2e`           | `/kino-pos-e2e`           | [브라우저 검사](kino-pos-e2e/SKILL.md)         |
| LangGraph 승인·재개 설계              | `$kino-agent-builder`     | `/kino-agent-builder`     | [비서](kino-agent-builder/SKILL.md)            |
| PR 지적 재현·수정·검증                | `$kino-review-fix`        | `/kino-review-fix`        | [리뷰 반영](kino-review-fix/SKILL.md)          |
| Git·노션 차이 확인과 요청 범위 동기화 | `$kino-doc-sync`          | `/kino-doc-sync`          | [문서](kino-doc-sync/SKILL.md)                 |
| FastAPI 경로·모델                     | `$fastapi`                | `/fastapi`                | [FastAPI](fastapi/SKILL.md)                    |
| 로컬 Playwright 시나리오              | `$webapp-testing`         | `/webapp-testing`         | [Anthropic](webapp-testing/SKILL.md)           |
| MCP 도구 설계                         | `$mcp-builder`            | `/mcp-builder`            | [Anthropic](mcp-builder/SKILL.md)              |
| LangGraph 구현 참고                   | `$langchain-build-agent`  | `/langchain-build-agent`  | [LangChain](langchain-build-agent/SKILL.md)    |
| 화면의 반복 장식과 배치 점검          | `$frontend-design-deslop` | `/frontend-design-deslop` | [Samber 연결](frontend-design-deslop/SKILL.md) |

예시 요청은 `$kino-api-sync 주문 생성 응답 차이를 파일과 줄 번호로 정리해 줘`, `/frontend-design-deslop 주문 장부에서 고객 식별을 방해하는 장식과 잘린 글자를 점검해 줘`처럼 쓴다.

외부 스킬은 KINO용 호출 파일을 통해 사용한다. 원본의 도구 권한은 상속하지 않는다. 원본 경로는 각 호출 파일에 있다.

- FastAPI는 고정 버전과 동기 SQLAlchemy를 유지한다. Playwright는 격리한 로컬 환경에서 가짜 데이터로 실행한다.
- MCP는 업무별로 범위를 좁히고 REST와 같은 Core 서비스를 호출한다. 외부 모델로 결과를 보내는 `evaluation.py`는 실행하지 않는다.
- LangChain은 LangGraph 부분만 참고한다. 외부 문서 MCP나 `submit_feedback`을 호출하지 않는다.
- Samber의 점검표는 주문 식별과 조작을 방해하는 요소를 찾는 데 쓴다.

외부 스킬은 구현 참고 자료다. KINO의 [업무 경계](../../AGENTS.md), 고정된 의존성, SEED·Pretendard·POS 화면 규칙을 우선한다. 외부 예제의 서버·추적·모델 호출이나 권한 설정은 설치에 포함되지 않는다. 새 MCP 등록, 배포, 데이터 전송은 각 작업의 권한 범위에서만 수행한다. CI 리뷰는 읽기 전용이며 도구 실행과 스킬 자동 호출을 하지 않는다.

## 공통 작업 규칙

- [Adapter 변경](adapter-change/SKILL.md)
- [개발 환경 준비](../../docs/development.md#environment)
- [계약 변경](contract-change/SKILL.md)
- [Git 작업 흐름](git-workflow/SKILL.md)
- [결정 기록](decision-record/SKILL.md)
- [화면 변경](frontend-change/SKILL.md)
- [멱등성·감사 기록](idempotency-audit/SKILL.md)
- [MCP Tool 변경](mcp-tool-change/SKILL.md)
- [매장 격리 검증](tenant-isolation-check/SKILL.md)
- [테스트 작성과 속성 기반 테스트](test-writing/SKILL.md)
- [화면 디자인 기준](ui-style/SKILL.md)
- [POS 화면 배치](pos-screen/SKILL.md)
- [새 모듈](new-module/SKILL.md)
- [변경 검증](verify-change/SKILL.md)

가져온 공유 Skills(원본 그대로, 출처·라이선스는 각 `vendor/*/SOURCE.md`):

- [테스트 먼저 쓰기](vendor/superpowers/test-driven-development/SKILL.md) ([superpowers 출처](vendor/superpowers/SOURCE.md)): 구현 전에 실패하는 테스트부터. test-writing 규칙이 우선
- [체계적 디버깅](vendor/superpowers/systematic-debugging/SKILL.md): 버그·실패 테스트의 원인부터 찾기
- [AI 티 걷어내기](vendor/samber/frontend-design-deslop/SKILL.md): 화면을 내보이기 전 [slop-checklist](vendor/samber/frontend-design-deslop/references/slop-checklist.md)로 점검. pos-screen·ui-style 규칙이 우선 ([출처·라이선스](vendor/samber/SOURCE.md))

## 외부 스킬 관리

[tools.json](../tools.json)의 커밋과 [FastAPI](vendor/fastapi/SOURCE.md), [Anthropic](vendor/anthropics/SOURCE.md), [LangChain](vendor/langchain/SOURCE.md), [Samber](vendor/samber/SOURCE.md)의 라이선스를 확인한다. 업데이트할 때는 원본 차이와 실행 파일을 검토하고, 출처·고정 커밋·폴더 해시를 함께 갱신한다. [테스트](../../tests/test_shared_skills.py)는 정렬된 각 파일의 상대 경로(UTF-8), NUL, SHA-256 원시 바이트를 순서대로 이어 SHA-256을 계산한다. 원본 예제는 제품 코드와 분리하며 설치 과정에서 실행하지 않는다.

아래 두 스킬은 필요할 때 개인 환경에 설치한다. 운영 DB는 ADR-017의 RDS PostgreSQL을 기준으로 한다.

| Skill                            | 언제                                   | 주의                                                     |
| -------------------------------- | -------------------------------------- | -------------------------------------------------------- |
| supabase-postgres-best-practices | 스키마·인덱스·migration·매장 격리 검토 | Supabase 채택과 무관하게 PostgreSQL에 적용               |
| seed-design                      | SEED 부품·토큰 사용법                  | pos-screen·ui-style이 우선. seed-docs MCP(opt-in)와 함께 |

## Agent plugins (project default)

저장소 [.claude/settings.json](../../.claude/settings.json)이 아래 플러그인을 팀 기본으로 켠다. 하네스와 CI는 플러그인 없이도 통과해야 한다. 기록은 [tools.json](../tools.json)의 `agentPlugins`.

| Plugin       | 하는 일                                                            | 주의                                                                                                                                                                 |
| ------------ | ------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| context-mode | 로그·테스트 출력·큰 파일 읽기를 로컬에 두고 요약만 컨텍스트에 넣음 | v2.2.20 고정, ELv2. `ctx_execute`는 내 계정 권한으로 코드를 실행하므로 권한 확인을 끄지 않는다. 유료 Context Mode Gateway는 쓰지 않는다(계정 생성·데이터 전송 금지). |

준비물: Node 24.15 이상. 윈도우는 [WSL2 절차](../../docs/development.md#windows-wsl2)대로 WSL2 Ubuntu 안에서 Claude Code를 실행한다(그러면 리눅스와 같아서 Git for Windows가 필요 없다).

처음 한 번(팀원마다):

1. 이 저장소 폴더에서 Claude Code를 열고 폴더 신뢰 창에서 신뢰를 고른다. 그러면 마켓플레이스가 등록된다.
2. `claude plugin install context-mode@context-mode --scope project`
3. Claude Code를 다시 시작하고 `/ctx-doctor`가 모두 PASS인지 본다.

이미 개인 범위로 설치한 사람(`claude plugin list`에 user로 보임)도 2번을 한 번 실행한다. 버전 올리기는 `.claude/settings.json`의 `ref`와 tools.json의 `pinnedVersion`을 같은 PR에서 바꾼다. 개인적으로 끄려면 `claude plugin disable context-mode@context-mode`(커밋하지 않음).
