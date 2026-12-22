# Decisions and open questions

[ADR-019](ADR-019-agent-first.md)에서 단일 비서 우선 검증을 결정했다. S1~S8의 재개 범위와 대체 SDK 채택은 미결이다.

[ADR-018](ADR-018-integrated-store-state.md)에서 한 매장의 통합 State Engine과 관찰 범위를 정했다. [기준선 v1.0](../architecture/baseline-v1.md)은 이 결정과 기존 D 항목을 연결한다. ADR-018은 학습 모델·보관·연동·운영 승인을 정하지 않는다. 해당 D 항목의 결정과 미결 사항을 구분한다.

| ID  | Decision                       | When              | Decision and remaining work                                                                                                                                                                                                                             |
| --- | ------------------------------ | ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| D01 | 첫 검증 업무·출시 기준         | 기준 확정         | [ADR-017](ADR-017-release-operations.md) 한 매장 마감 비교. 14일 이상·실주문 500건 이상, 오류 5종 각 0건, 20% 이상 단축, 복구 3회 연속 성공. POS 완전 대체 시점 별도.                                                                                   |
| D02 | 주문 변경·취소                 | 일부 결정         | [ADR-017](ADR-017-release-operations.md) [ADR-014](ADR-014-order-edits-and-contacts.md) 유지. 조리 중 주방 확인, 취소 사유·점주 승인·폐기 기록. 부분 취소·외부 동기화 세부 기준은 남는다.                                                               |
| D03 | 재고                           | 일부 결정         | [ADR-017](ADR-017-release-operations.md) 접수 예약·조리 시작 소비·전 취소 해제·이후 폐기 확인. 부족 경고만 적용. 단위 환산과 원장 구현은 남는다.                                                                                                        |
| D04 | AI 실행 범위                   | 기준 확정         | [ADR-017](ADR-017-release-operations.md) 권한 내 조회·초안과 건별 사람 확인까지 허용한다. 고위험 업무는 별도 점주 승인. 사전 조건 자동 변경은 제외한다.                                                                                                 |
| D05 | 영수증·장치                    | 일부 결정         | [ADR-017](ADR-017-release-operations.md) Windows KINO Bridge, 고객·주방·배달용과 재발급 구분. 장치 모델·출력 항목 미정.                                                                                                                                 |
| D06 | 운영 환경·인증·비용            | 일부 결정         | [ADR-017](ADR-017-release-operations.md) AWS 서울·RDS 14일·Cognito 매장별 계정. 예산·배포 권한 별도. 로컬은 [ADR-003](ADR-003-local-dev-database.md).                                                                                                   |
| D07 | WebSocket 또는 Realtime        | KDS 구현 전       | 재연결·권한·누락 복구 비교 · [로컬 실험](ADR-016-local-validation.md) 모의 단절 후 재조회만 검증한다. 운영 전송 방식은 미정.                                                                                                                            |
| D08 | 계약 코드 생성 방식            | 결정됨            | [ADR-013](ADR-013-python-api-contracts.md)에 따라 Python 계약 모델 → OpenAPI → TypeScript. 기반 PR 4에서 공통 계약 생성·CI를 도입하고 POS는 별도 PR로 전환                                                                                              |
| D09 | 개인정보·복구                  | 일부 결정         | [ADR-017](ADR-017-release-operations.md) RPO 5분·RTO 30분 이하 목표. [ADR-014](ADR-014-order-edits-and-contacts.md)의 선택 등록 유지. 항목별 기한·열람자 검토. [ADR-010](ADR-010-shared-writes.md)의 달력 3개월은 멱등 키에만 적용.                     |
| D10 | GitHub 팀원/리뷰어·브랜치 보호 | 결정됨            | [ADR-002](ADR-002-team-workflow.md), [ADR-009](ADR-009-ai-roles.md). 사람 승인 필수 전환은 제품 코드 시작 시 재검토                                                                                                                                     |
| D11 | 영수증·결제                    | 일부 결정         | [ADR-017](ADR-017-release-operations.md) 수동 외부 카드 확인, 현금·앱 선결제·미수·부분 수금. VAN 제외. 발급 이력 소유와 수금 확인 근거 검토.                                                                                                            |
| D12 | 브랜드 색 확정                 | 실매장 화면 전    | 부품 라이브러리(SEED)·글꼴(Pretendard)은 [ADR-007](ADR-007-ui-library-font.md). [POS B안](ADR-011-pos-preview.md) 색은 임시값                                                                                                                           |
| D13 | 트랜잭션                       | 일부 결정         | [ADR-017](ADR-017-release-operations.md) [ADR-015](ADR-015-order-transaction.md)의 주문 생성 원자성과 커밋 후 외부 호출 유지. 재고·주방의 업무 시점은 확정했으며 트랜잭션 경계는 별도.                                                                  |
| D14 | 개발 순서·담당                 | 일부 결정         | [ADR-017](ADR-017-release-operations.md) [ADR-006](ADR-006-backend-stack-and-owners.md)·[ADR-016](ADR-016-local-validation.md) 이후 M6~M9 순서 반영. 후속 담당·일정과 박성근 개인 수락은 미확인.                                                        |
| D15 | 발주의 MVP 포함 여부·구현 시점 | 재고 구현 후 검토 | 전체 범위엔 포함, 시점 미정                                                                                                                                                                                                                             |
| D16 | AI 실행 구성                   | 방향 확정         | [ADR-017](ADR-017-release-operations.md) [ADR-012](ADR-012-langgraph-agent-runtime.md) 유지. Python·LangGraph·MCP·PostgreSQL, 경량 OpenAI 모델 우선 평가. [AF-01](ADR-019-agent-first.md) 비교 후 교체 여부 별도 결정. 모델·버전·상한액·전송 필드 검토. |

결정되면 관련 정본과 필요 시 ADR을 같은 PR에서 갱신한다. 구현 편의를 위해 미결정 항목을 조용히 닫지 않는다.

[ADR-016](ADR-016-local-validation.md)의 가짜 매장 실험은 위 운영 정책을 확정하지 않는다.
