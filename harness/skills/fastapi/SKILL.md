---
name: fastapi
description: KINO Core API의 FastAPI 라우트, 의존성 주입, 요청 검증과 응답 모델을 구현하거나 점검할 때 사용한다.
---

[계약 변경 절차](../contract-change/SKILL.md)를 먼저 적용한 뒤 [FastAPI 원본](../vendor/fastapi/fastapi/SKILL.md)에서 필요한 예제만 참고한다.

- [Core API 의존성](../../../apps/core-api/pyproject.toml)과 [잠금 파일](../../../uv.lock)에 고정된 버전에서 지원하는지 확인한다. 새 파라미터를 쓰기 전에 설치된 버전의 시그니처와 테스트로 동작을 검증한다.
- 라우트는 인증된 사용자 문맥과 입력을 Core의 Application Service로 전달하고 계약에 맞게 응답한다. 동기 SQLAlchemy 경로를 유지한다. 예제에 나온 SQLModel 도입, 패키지 갱신이나 FastAPI Cloud 배포를 수행하지 않는다.
- 응답 타입, 상태 코드, 다른 매장 접근 거부를 테스트하고 주문 생성 경로는 [클라이언트와 Mock](../kino-api-sync/SKILL.md)도 대조한다.
