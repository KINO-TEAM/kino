# Shared skills

도구별 자동 검색에 의존하지 않는다. AGENTS.md와 이 목록으로 필요한 파일을 읽는다. 로컬 개인 Skills와 충돌하면 프로젝트의 승인된 범위를 우선한다.

- [Adapter 변경](adapter-change/SKILL.md)
- [개발 환경 준비](dev-setup/SKILL.md)
- [계약 변경](contract-change/SKILL.md)
- [Git 작업 흐름](git-workflow/SKILL.md)
- [DB 변경](database-change/SKILL.md)
- [결정 기록](decision-record/SKILL.md)
- [화면 변경](frontend-change/SKILL.md)
- [멱등성·감사 기록](idempotency-audit/SKILL.md)
- [MCP Tool 변경](mcp-tool-change/SKILL.md)
- [속성 기반 테스트](property-testing/SKILL.md)
- [매장 격리 검증](tenant-isolation-check/SKILL.md)
- [테스트 작성](test-writing/SKILL.md)
- [화면 디자인 기준](ui-style/SKILL.md)
- [POS 화면 배치](pos-screen/SKILL.md)
- [새 모듈](new-module/SKILL.md)
- [변경 검증](verify-change/SKILL.md)

가져온 공유 Skills(원본 그대로, 출처·라이선스는 각 `vendor/*/SOURCE.md`):

- [테스트 먼저 쓰기](vendor/superpowers/test-driven-development/SKILL.md) ([superpowers 출처](vendor/superpowers/SOURCE.md)): 구현 전에 실패하는 테스트부터. test-writing 규칙이 우선
- [체계적 디버깅](vendor/superpowers/systematic-debugging/SKILL.md): 버그·실패 테스트의 원인부터 찾기
- [화면 시각 방향](vendor/anthropics/frontend-design/SKILL.md): 소개·랜딩 화면의 글꼴·색·배치 방향. ui-style 규칙이 우선 ([출처·라이선스](vendor/anthropics/SOURCE.md))
- [AI 티 걷어내기](vendor/samber/frontend-design-deslop/SKILL.md): 화면을 내보이기 전 [slop-checklist](vendor/samber/frontend-design-deslop/references/slop-checklist.md)로 점검. pos-screen·ui-style 규칙이 우선 ([출처·라이선스](vendor/samber/SOURCE.md))

## External skills (personal install, pinned)

아래 외부 Skills는 저장소에 복사하지 않고 [tools.json](../tools.json)의 `externalSkills`에 고정 커밋으로 기록한다. 필요한 사람만 개인 환경(`~/.claude/skills/` 등)에 설치한다. 위 `vendor/`의 공유 Skills는 예외로 원본과 라이선스를 함께 저장소에 둔다. 아래 kino-\* Skills와 규칙이 다르면 kino-\* 쪽을 따른다.

| Skill                            | 언제                                   | 주의                                                                        |
| -------------------------------- | -------------------------------------- | --------------------------------------------------------------------------- |
| mcp-builder                      | Core API의 MCP 엔드포인트·Tool 설계    | "API 전체 노출" 권고 대신 mcp-tool-change의 업무 단위 좁은 Tool 원칙을 따름 |
| webapp-testing                   | POS GUI·KDS를 Playwright로 확인        | 로컬 개발 서버만 대상                                                       |
| supabase-postgres-best-practices | 스키마·인덱스·migration·매장 격리 검토 | Supabase 채택과 무관하게 PostgreSQL에 적용                                  |
| supabase                         | Supabase Auth·Realtime·RLS 작업        | D06에서 Supabase 채택 후에만                                                |
| seed-design                      | SEED 부품·토큰 사용법                  | pos-screen·ui-style이 우선. seed-docs MCP(opt-in)와 함께                    |

설치 예: `git clone https://github.com/anthropics/skills /tmp/as && git -C /tmp/as checkout <tools.json의 커밋> && cp -r /tmp/as/skills/mcp-builder ~/.claude/skills/`.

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
