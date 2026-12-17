# ADR-009: 구현과 PR 리뷰 역할 분담

Status: accepted, 2026-12-17. 오현석 결정. ADR-002의 Q1·Q6 중 AI 구현·리뷰 담당을 갱신한다.

## Context

두 개발자가 서로 다른 AI 도구로 작업해도 동일한 저장소 규칙으로 구현과 검토를 진행해야 한다.

## Decision

Codex가 구현·테스트·PR 준비와 리뷰 지적 수정을 맡는다. Claude Code가 PR을 독립적으로 검토하고 수정 결과를 확인한다. 두 도구는 [AGENTS.md](../../AGENTS.md)와 [공유 스킬](../../harness/skills/README.md)을 따른다. [개발 가이드](../development.md#collaboration)에 인계 절차를 둔다.

## Alternatives and consequences

도구별 규칙을 복제하면 요구사항이 달라질 수 있어 공통 지침을 유지한다. 기존 사람의 병합 결정권과 Claude의 병합 후 노션 담당은 유지한다. 외부 서비스의 자동 리뷰 설정은 별도다.

## Evidence

2026-12-17 오현석이 Codex로 코드를 작성하고 Claude로 PR을 리뷰하며 양쪽에 같은 개발 규칙을 적용하도록 요청했다.
