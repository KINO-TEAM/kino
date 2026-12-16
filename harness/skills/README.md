# Shared skills

도구별 자동 검색에 의존하지 않는다. AGENTS.md와 이 목록으로 필요한 파일을 읽는다. 로컬 개인 Skills와 충돌하면 프로젝트의 승인된 범위를 우선한다.

- [Adapter 변경](adapter-change/SKILL.md)
- [계약 변경](contract-change/SKILL.md)
- [DB 변경](database-change/SKILL.md)
- [결정 기록](decision-record/SKILL.md)
- [화면 변경](frontend-change/SKILL.md)
- [멱등성·감사 기록](idempotency-audit/SKILL.md)
- [MCP Tool 변경](mcp-tool-change/SKILL.md)
- [매장 격리 검증](tenant-isolation-check/SKILL.md)
- [테스트 작성](test-writing/SKILL.md)
- [새 모듈](new-module/SKILL.md)
- [변경 검증](verify-change/SKILL.md)

## External skills (personal install, pinned)

검증된 외부 Skills는 저장소에 복사하지 않고 [tools.json](../tools.json)의 `externalSkills`에 고정 커밋으로 기록한다. 필요한 사람만 개인 환경(`~/.claude/skills/` 등)에 설치한다. 아래 kino-\* Skills와 규칙이 다르면 kino-\* 쪽을 따른다.

| Skill                            | 언제                                              | 주의                                                                            |
| -------------------------------- | ------------------------------------------------- | ------------------------------------------------------------------------------- |
| mcp-builder                      | Core API의 MCP 엔드포인트·Tool 설계               | "API 전체 노출" 권고 대신 mcp-tool-change의 업무 단위 좁은 Tool 원칙을 따름     |
| webapp-testing                   | POS GUI·KDS를 Playwright로 확인                   | 로컬 개발 서버만 대상                                                           |
| frontend-design                  | POS GUI·KDS 화면 방향 잡기                        | frontend-change의 접근성·상태 규칙 우선                                         |
| supabase-postgres-best-practices | 스키마·인덱스·migration·매장 격리 검토            | Supabase 채택과 무관하게 PostgreSQL에 적용                                      |
| supabase                         | Supabase Auth·Realtime·RLS 작업                   | D06에서 Supabase 채택 후에만                                                    |
| test-driven-development          | 구현 전에 실패하는 테스트부터 쓰기                | superpowers 플러그인 전체가 아니라 이 Skill 폴더만 복사. test-writing 규칙 우선 |
| systematic-debugging             | 버그·실패 테스트의 원인부터 찾기                  | 이 Skill 폴더만 복사                                                            |
| property-based-testing           | 금액·수량·단위 환산·상태 전이를 Hypothesis로 검사 | CC-BY-SA-4.0이라 저장소에 복사하지 않고 개인 설치만                             |

설치 예: `git clone https://github.com/anthropics/skills /tmp/as && git -C /tmp/as checkout <tools.json의 커밋> && cp -r /tmp/as/skills/mcp-builder ~/.claude/skills/`. superpowers는 `skills/<이름>`, trailofbits/skills는 `plugins/property-based-testing/skills/property-based-testing` 폴더를 같은 방식으로 복사한다.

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
