# ADR-009: 구현과 PR 리뷰 역할 분담

Status: accepted, 2026-12-17. 오현석 결정. ADR-002의 Q1·Q6 중 AI 구현·리뷰 담당을 갱신한다.

## Context

두 개발자가 서로 다른 AI 도구로 작업해도 동일한 저장소 규칙으로 구현과 검토를 진행해야 한다.

## Decision

개발자가 PR마다 구현과 리뷰를 맡을 도구를 정해 PR 본문에 기록한다. Codex 구현·Claude Code 리뷰와 Claude Code 구현·Codex 리뷰를 모두 지원한다. 구현 담당은 테스트·PR 준비와 리뷰 지적 수정을 맡고, 리뷰 담당은 독립적으로 검토하고 수정 결과를 확인한다. 두 도구는 [AGENTS.md](../../AGENTS.md)와 [공유 스킬](../../harness/skills/README.md)을 따른다. [개발 가이드](../development.md#collaboration)에 인계 절차를 둔다.

## Alternatives and consequences

도구별 규칙을 복제하면 요구사항이 달라질 수 있어 공통 지침을 유지한다. [ADR-031](ADR-031-virtual-store.md)은 현석이 직접 일괄 지시한 가상 구현 PR의 처리 범위를 정한다. 기존 사람의 병합 결정권과 Claude의 병합 후 노션 담당은 유지한다. 외부 서비스의 자동 리뷰 설정은 별도다.

## Evidence

2026-12-17 오현석이 개발자마다 구현과 리뷰에 쓰는 도구가 서로 바뀔 수 있으며 공통 개발 규칙을 적용해야 한다고 설명했다.
