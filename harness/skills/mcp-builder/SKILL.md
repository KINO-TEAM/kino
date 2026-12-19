---
name: mcp-builder
description: KINO Core API에서 Python MCP 도구의 입력, 출력, 권한과 오류 계약을 설계하고 검증할 때 사용한다.
---

[MCP 업무 경계](../mcp-tool-change/SKILL.md)를 먼저 읽고 [Anthropic 원본](../vendor/anthropics/mcp-builder/SKILL.md)에서 스키마와 오류 설명 예제만 참고한다.

- 허용된 업무 한 가지에 필요한 입력과 결과만 노출한다. API 전체를 도구로 변환하지 않는다. `apps/core-api`의 Python 도구는 REST와 같은 Application Service를 호출한다. 별도 서버, 범용 SQL 도구, DB 직접 접근을 추가하지 않는다.
- 원본의 네트워크 자료 수집, 미고정 `requirements.txt` 설치와 `scripts/evaluation.py` 실행을 생략한다. 평가 스크립트는 도구 출력을 외부 모델에 전송할 수 있다.
- 가짜 입력으로 REST와 도구의 결과 일치, 다른 매장 접근 거절, 미승인 변경 거부와 중복 실행을 확인한다.
