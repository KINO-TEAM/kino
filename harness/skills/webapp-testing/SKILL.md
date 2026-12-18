---
name: webapp-testing
description: KINO POS와 KDS의 로컬 브라우저 동작을 Playwright로 재현하거나 테스트 시나리오를 작성할 때 사용한다.
---

[로컬 POS 검사](../kino-pos-e2e/SKILL.md)의 실행 환경을 준비하고 [Anthropic 원본](../vendor/anthropics/webapp-testing/SKILL.md)에서 요소 탐색과 상태 대기 예제를 참고한다.

- 격리된 브라우저 프로필에서 로컬 연습 모드와 가짜 데이터만 사용한다. 실제 결제, 매장 API, 사용자 세션으로 테스트하지 않는다.
- 원본에 포함된 서버 실행 도우미와 예제를 자동 실행하지 않는다. 필요한 명령, 의존성, 요청 대상과 파일 쓰기 경로를 먼저 확인한다.
- 실패한 동작, 기대 결과, 실제 결과를 남긴다. 캡처와 로그를 공유하기 전에 주소·메모·연락처와 인증 정보를 가린다.
