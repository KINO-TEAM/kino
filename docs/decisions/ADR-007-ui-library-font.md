# ADR-007: UI component library and font

Status: accepted, 2026-12-17. 사용자(오현석) 결정: POS 화면 부품 라이브러리는 당근 SEED Design, 글꼴은 Pretendard. 브랜드 색 확정은 D12에 남긴다.

## Context

POS 화면 MVP(`apps/web`, PR #24)는 라이브러리 없이 CSS 토큰만으로 만들었는데, 사용자가 "너무 AI스럽다"고 평가했다. 실제 POS(토스포스·오케이포스·콜신저)를 조사해 [kino-pos-screen](../../harness/skills/pos-screen/SKILL.md) 규칙을 만들었고, 버튼·탭·대화상자·입력 같은 기본 부품은 직접 만들지 않고 검증된 한국어 서비스용 디자인 시스템을 쓰기로 했다. [D12](open-questions.md)는 "UI 부품 라이브러리·브랜드 색·글꼴"이었다.

## Decision

- 부품 라이브러리: SEED Design(`@seed-design/react`, `@seed-design/css`, Apache-2.0). 버전은 `apps/web/package.json`에 고정한다. SEED에 있는 부품은 직접 만들지 않는다.
- 글꼴: Pretendard(`pretendard` 패키지, SIL OFL-1.1), 저장소 안에서 번들한다(외부 CDN 없음).
- 토큰: SEED 변수를 기본으로 쓰고, KINO에 맞게 바꿀 값(브랜드 색, POS 밀도)만 `apps/web/src/shared/styles/tokens.css`에서 덮어쓴다. 글자 크기 조절은 SEED `--seed-font-size-multiplier`로 한다.
- 도구: SEED 문서 MCP(`@seed-design/docs-mcp`)는 opt-in, SEED Skill은 개인 설치로 [tools.json](../../harness/tools.json)에 고정 기록한다. AI 티 점검용 `frontend-design-deslop`(MIT)는 `harness/skills/vendor/samber/`에 원본 그대로 둔다.
- 이 결정은 브랜드 색을 정하지 않는다. 로고 시안 색(`#C74520`, `#222921`)을 임시로 쓰고 D12에서 확정한다.

## Alternatives and consequences

- shadcn/ui + Tailwind: 부품 품질은 좋지만 지금 가장 흔한 "AI 기본 모양"이고, 한국어 서비스 기준 부품(수량 선택, 한국어 글자 크기 단계)이 없다.
- 직접 만든 CSS만: 의존성은 없지만 부품마다 접근성·상태(눌림·막힘·초점)를 다시 만들어야 하고 MVP 화면이 실제로 어색했다.
- SEED는 원래 모바일 앱용이라 가로 태블릿 POS의 빽빽한 타일·표는 KINO가 직접 배치한다. SEED 메이저 버전 변경은 별도 PR에서 화면 확인 후 올린다.
- 번들 크기: SEED 전체 CSS를 불러와 커진다. 필요하면 `@seed-design/vite-plugin`으로 줄인다.

## Evidence

2026-12-17 프로젝트 스레드에서 사용자 결정: 스킬 탐색 결정 카드에서 "deslop 스킬 + SEED + POS 스킬 (추천)" 선택, POS 화면 조사 후 "구성안대로 진행 (추천)" 선택(구성안에 SEED + Pretendard 포함).
