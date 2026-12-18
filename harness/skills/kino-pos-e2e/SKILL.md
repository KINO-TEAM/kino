---
name: kino-pos-e2e
description: 로컬 POS의 주문 상세·수정·취소, 키노 비서 창을 실제 브라우저로 검사하거나 Playwright 회귀 시나리오를 추가할 때 사용한다. 브라우저 실행과 패키지 설치는 사용자가 요청한 범위에서만 수행한다.
---

[화면 기준](../pos-screen/SKILL.md)을 참고한다. 매장 운영 데이터와 실제 결제는 사용하지 않는다.

저장소 루트에서 `./kino bootstrap`을 마친 환경을 사용한다. 웹 개발 서버와 검사를 별도 터미널에서 실행한다.

```sh
cd apps/web && ./node_modules/.bin/vite --host 127.0.0.1 --port 5139 --strictPort
```

```sh
.tools/uv/bin/uv run --locked --isolated --only-group pos-e2e python harness/skills/kino-pos-e2e/smoke.py
```

이 검사는 선택 사항이다. 위 명령은 별도 환경에서 `uv.lock`에 고정된 선택 그룹 `pos-e2e`의 Playwright와 하위 의존성을 내려받을 수 있다. 기본 브라우저는 설치된 Chrome이다. Chromium 설치에는 별도 바이너리 다운로드가 필요하다. Chrome이 없고 설치를 요청받은 경우에만 같은 uv 옵션으로 `python -m playwright install chromium`을 한 번 실행한 뒤 검사에 `--chromium`을 붙인다. 별도 브라우저 프로필과 로컬 연습 모드에서만 동작한다.

- 스크립트는 주문 행을 열고, 가짜 메모 편집을 취소해 원래 값이 유지되는지 검사한다. 이어 비서 창을 열고 닫는다. 저장과 수금은 실행하지 않는다.
- 주문 저장·옵션·수금 변경 시에는 가짜 데이터로 금액 일치, 취소, 중복 클릭, 응답 유실 후 재조회를 별도 시나리오로 추가한다. 실제 API 연동은 연습 모드 결과와 구분한다.
- 실패하면 뷰포트, 조작 순서, 기대·실제 결과만 먼저 남긴다. 캡처를 공유하기 전에 메모·전화번호·주소와 세션 정보를 가린다.
