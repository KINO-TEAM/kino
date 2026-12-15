# Shared skills

도구별 자동 검색에 의존하지 않는다. AGENTS.md와 이 목록으로 필요한 파일을 읽는다. 로컬 개인 Skills와 충돌하면 프로젝트의 승인된 범위를 우선한다.

- [계약 변경](contract-change/SKILL.md)
- [DB 변경](database-change/SKILL.md)
- [결정 기록](decision-record/SKILL.md)
- [화면 변경](frontend-change/SKILL.md)
- [MCP Tool 변경](mcp-tool-change/SKILL.md)
- [새 모듈](new-module/SKILL.md)
- [변경 검증](verify-change/SKILL.md)

## External skills (personal install, pinned)

검증된 외부 Skills는 저장소에 복사하지 않고 [tools.json](../tools.json)의 `externalSkills`에 고정 커밋으로 기록한다. 필요한 사람만 개인 환경(`~/.claude/skills/` 등)에 설치한다. 아래 kino-\* Skills와 규칙이 다르면 kino-\* 쪽을 따른다.

| Skill                            | 언제                                   | 주의                                                                        |
| -------------------------------- | -------------------------------------- | --------------------------------------------------------------------------- |
| mcp-builder                      | Core API의 MCP 엔드포인트·Tool 설계    | "API 전체 노출" 권고 대신 mcp-tool-change의 업무 단위 좁은 Tool 원칙을 따름 |
| webapp-testing                   | POS GUI·KDS를 Playwright로 확인        | 로컬 개발 서버만 대상                                                       |
| frontend-design                  | POS GUI·KDS 화면 방향 잡기             | frontend-change의 접근성·상태 규칙 우선                                     |
| supabase-postgres-best-practices | 스키마·인덱스·migration·매장 격리 검토 | Supabase 채택과 무관하게 PostgreSQL에 적용                                  |
| supabase                         | Supabase Auth·Realtime·RLS 작업        | D06에서 Supabase 채택 후에만                                                |

설치 예: `git clone https://github.com/anthropics/skills /tmp/as && git -C /tmp/as checkout <tools.json의 커밋> && cp -r /tmp/as/skills/mcp-builder ~/.claude/skills/`.
