# ADR-028 · 클라우드 비서와 매장 실시간 통신

Status: accepted, 2026-12-26 KST. 오현석이 클라우드 MCP Client와 Host·Server 배치, GUI 맥락 계약과 실시간 통신 방향을 확정했다. 메시지 필드와 시험값은 [계약 초안](../contracts/gui-agent-context-v1.md)에서 검증한다.

## Context

점주는 42번 주문서를 연 상태에서 43번 접수 알림을 받는다. 비서는 사용자가 본 주문과 최근 접수를 구분하고, 주방은 비서 상태와 무관하게 접수한 주문을 확인해야 한다. [ADR-023](ADR-023-electron-pos.md)과 [ADR-024](ADR-024-mvp-six.md)의 책임을 유지한다.

## Decision

- Electron은 GUI 상태와 선택을 로컬에 유지한다. 자연어 판단은 클라우드의 Python Agent Runtime이 맡는다. 이 Host가 LangChain·LangGraph와 MCP Client를 관리한다. POS에는 별도 자연어 분류기, LLM, MCP Client·Server를 두지 않는다.
- MCP Server는 Core API 내부에서 REST와 동일한 업무 서비스를 호출한다. 외부에 MCP를 공개하지 않는다. Agent에는 DB·Redis 자격 증명이나 직접 접근 권한을 주지 않는다. 대화 참조가 필요하면 MCP로 Core의 제한된 어댑터를 호출한다.
- D07의 제품 통신은 HTTPS REST와 WebSocket(WSS)을 병행한다. REST로 거래를 저장·조회한다. 질문 시점의 화면, 필요한 추가 정보, 답변 스트림, 허용된 UI 동작·결과와 변경 알림은 WSS로 교환한다. 기기에서 먼저 연결한다. 주문과 함께 커밋한 Outbox를 Worker가 처리한다. 알림 손실은 재조회로 복구한다.
- 창 열기·강조는 Electron의 허용된 함수만 실행한다. 출력 등 장치 작업은 [Windows Bridge와 승인 기준](ADR-017-release-operations.md)에 따른다. 주방 완료, 플랫폼 통지, 수금은 각각 독립된 사실이다. 일반 POS와 주방은 비서 없이 동작해야 한다.
- 데모에서는 개발 PC의 별도 프로세스와 Supabase PostgreSQL을 사용한다. 합성 통신 실험은 기존 데모 DB와 분리한다. 운영은 AWS 서울 ECS Fargate의 별도 Agent·Core 서비스와 RDS를 목표로 한다. 별도 MCP 전용 서버 인스턴스는 필요 없다.

## Alternatives and consequences

화면 확인은 네트워크 없이 처리할 수 있다. 여러 도구가 필요한 업무는 서버 가까이에서 호출하고 견적은 가능한 한 한 번에 계산한다. 업무별 로컬·클라우드 이중 의도 분기는 유지하지 않는다. 대신 클라우드가 끊기면 비서가 제한된다. [장애 복귀 기준](../architecture/security-reliability.md)에 따라 Core 장애 시 미확인 거래를 보류하고 기존 POS로 복귀한다. 오프라인 확정 주문은 이번 범위 밖이다.

Supabase는 [Edge Functions에 MCP Server 배포](https://supabase.com/docs/guides/ai-tools/byo-mcp)를 지원한다. [Deno 기반 실행 환경](https://supabase.com/docs/guides/functions)과 [실행 시간 제한](https://supabase.com/docs/guides/functions/limits)을 고려해 기존 Python Host를 그대로 옮기거나 Core 권한·거래 로직을 Edge에 복제하지 않는다. Supabase 관리용 MCP에 매장 업무를 위임하지 않는다.

[미결정 목록](open-questions.md)의 D07 운영 게이트웨이·연결 한도, D09 보존, D13 재처리, D16 모델·비용은 남아 있다. 실제 기기 연결, 외부 모델 전송, 유료 인프라, 학습, 실거래 쓰기를 승인한 결정은 아니다.

## Evidence

- [MCP Host와 Client](https://modelcontextprotocol.io/specification/latest/architecture), [전송 규격](https://modelcontextprotocol.io/specification/latest/basic/transports). GUI의 WSS는 KINO 앱 통신이다. 내부 MCP는 Streamable HTTP를 우선 검토한다.
- 2026-12-26 KST 설계 대화에서 확인한 별도 합성 실험. 원자료와 실행 스크립트가 저장소에 없어 이 수치는 재현 불가능한 참고값이다. Mac Electron과 서울 임시 서버에서 같은 LangGraph JS와 MCP SDK, 합성 SQLite 주문을 사용했다. 시나리오별 각 160회, 선택 조회 중앙값은 앱 22.5ms·서버 23.85ms, 순차 3회 견적은 67.05ms·27.90ms, 통합 견적은 22.70ms·24.20ms였다. 실제 모델 생성, Windows, Python 서비스 및 WSS의 성능 보장은 아니다.
- [기준 main](https://github.com/KINO-TEAM/kino/commit/c383a2f0f98d7f58b9c32db2eb37a01f081e18bb)의 [합성 평가](../architecture/af-03-replay.md)와 [주문 저장 계약](../contracts/pos-agent-v1.md)을 유지한다. WIRE 작업의 완료와 운영 연결은 별도 증거로 확인한다.
