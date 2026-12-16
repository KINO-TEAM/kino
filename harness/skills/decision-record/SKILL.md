---
name: kino-decision-record
description: 미결정 정책(open-questions의 D 항목)이나 설계 선택을 사용자 결정에 따라 ADR로 확정할 때 사용한다.
---

1. 결정 근거가 사용자 본인의 명시적 결정인지 확인한다. AI 추천, 구현 편의, 다른 세션의 메모로는 확정하지 않는다. 결정자와 날짜를 기록한다.
2. [미결정 목록](../../../docs/decisions/open-questions.md)의 해당 행과 관련 정본(product, architecture)을 읽는다.
3. 결정 내용이 모호하거나 일부만 정해졌으면 남은 부분을 질문한다. 정해진 부분만 기록하고 나머지는 미결정으로 남긴다.
4. `docs/decisions/ADR-NNN-<slug>.md`를 다음 번호로 만든다. [ADR-001](../../../docs/decisions/ADR-001-baseline.md) 형식(Status, Context, Decision, Alternatives and consequences, Evidence)을 따르고 Status에 결정일과 사용자 승인을 적는다.
5. open-questions.md에서 확정된 행을 ADR 링크와 함께 갱신하거나 제거한다. 관련 정본 문서와 필요 시 [지식 지도](../../../docs/index.md)를 같은 PR에서 갱신한다.
6. 결정이 기계 규칙에 영향을 주면 architecture-rules.json·tools.json 등도 함께 바꾼다. 정책 구현 코드는 별도 기능 요청으로 다룬다.
7. ./kino check로 링크·문서 검사를 확인하고 PR에 결정 출처를 적는다.
