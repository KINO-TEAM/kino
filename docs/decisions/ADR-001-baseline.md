# ADR-001: Basic development harness

Status: accepted for harness setup, 2026-12-15. 사용자 승인: 기본 하네스/개발 환경 구축 및 KINO-TEAM/kino 공개 저장소 생성.

## Context

2명의 개발자와 각자의 AI가 같은 설계·계약·검증 명령을 공유해야 한다. 현재 제품 구현은 하지 않는다.

## Decision

Monorepo에 문서·규칙·Skills·고정 도구·CI를 함께 버전 관리한다. 루트 AGENTS.md는 진입점이다. Python 3.12/Node 24 기반 도구를 구성하고 제품 스택은 첫 기능 구현 시 검증한다. 로컬 uv/pnpm은 .tools에 설치하고 전역 설정을 변경하지 않는다.

## Alternatives and consequences

거대한 단일 지침은 탐색·정합성 유지가 어렵다. 각 도구별 독립 지침 복사는 드리프트가 생긴다. 공유 Markdown과 실행 가능한 CLI를 선택하되 AI 도구의 자동 Skills 검색 방식은 강제하지 않는다.
기계 규칙은 AST import·문서 링크·설정 정합성을 검사한다. 제품 보안이나 정책 의미를 완전히 검증하지 못한다.

## Evidence

[OpenAI Harness Engineering](https://openai.com/index/harness-engineering/)의 저장소 지식·탐색 지도·자동 제약과 [Google behavioral evaluation](https://developers.googleblog.com/the-anatomy-of-harness-engineering-how-to-evaluate-iterate-and-guard-ai-coding-agents/)의 관찰 가능한 행동 평가를 참고한다. 벤더 종속 실행 프레임워크는 도입하지 않는다.
