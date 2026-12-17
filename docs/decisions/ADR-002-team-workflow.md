# ADR-002: Team workflow and environment rules

Status: accepted, 2026-12-16. 사용자(오현석) 결정: 개발 환경 규격화 검토의 추천안 Q1~Q4, Q6, Q7 채택(Q5 로컬 DB는 별도 논의). D10을 닫는다. 2026-12-17 Q1·Q6의 AI 역할은 [ADR-009](ADR-009-ai-roles.md)로 변경했다.

## Context

2명의 개발자가 각자 AI 도구와 함께 같은 저장소를 쓴다. 저장소는 공개이고, main 보호·비밀값 검사·합치기 방식이 정해지지 않았다. 사람 리뷰를 필수로 하면 한 명이 바쁠 때 작업이 멈춘다.

## Decision

- Q1 합치기 조건: PR과 CI(`harness`) 통과 필수. AI 리뷰 담당은 [ADR-009](ADR-009-ai-roles.md)를 따른다. 사람 리뷰는 권장. 사람 승인 필수 전환은 제품 코드 시작 시 재검토.
- Q2 커밋·PR: `type(scope): 요약` 형식, squash만 허용, 합친 뒤 브랜치 자동 삭제.
- Q3 커밋 직전 훅: 비밀값 검사만 강제(`./kino bootstrap`이 설치), 포맷은 선택(편집기·`./kino format`, CI가 최종 확인).
- Q4 비밀값: 팀 공용 비밀번호 관리자에 보관하고 로컬 `.env`로 쓴다. 저장소에는 `.env.example`의 변수 이름만 둔다. 구체 제품은 팀이 고른다.
- Q6 AI 권한: AI는 PR까지. 합치기 결정은 사람. AI는 승인·저장소 설정 변경을 하지 않는다. 머지 후 노션 갱신은 Claude 담당이다.
- Q7 devcontainer·mise: 도입하지 않는다. 로컬 DB 도입(D06) 때 devcontainer를 다시 검토한다.
- 공통 지침은 AGENTS.md 하나이며 CLAUDE.md를 만들지 않는다. VS Code 공유 설정을 저장소에 둔다.

세부 규칙의 정본은 [개발 가이드](../development.md#collaboration)다.

## Alternatives and consequences

사람 승인 필수(Q1-A)는 2인 팀에서 병목이라 보류했다. 보호 규칙이 없으면(Q1-C) 실수로 main이 깨질 수 있다. 훅에서 포맷까지 강제하면 커밋이 느려지고 편집기 설정과 겹친다. 자체 비밀값 검사는 흔한 모양만 잡으므로 GitHub 비밀값 검사·푸시 보호와 함께 쓴다. GitHub 보호 규칙과 저장소 설정은 파일로 적용되지 않아 관리자가 GitHub 설정에서 직접 켠다.

## Evidence

[Codex code review in GitHub](https://developers.openai.com/codex/integrations/github), [Claude Code AGENTS.md 지원](https://claude.com/changelog/claude-code-reads-agents-md), [GitHub push protection](https://docs.github.com/en/code-security/secret-scanning/introduction/about-push-protection).
