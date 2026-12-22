# CLEAN-02 · 구형 주문 상세 창의 CSS 정리

[첫 감사](CLEAN-01.md)에서 식별한 삭제 후보 한 묶음을 정리했다. [#109 병합](https://github.com/KINO-TEAM/kino/pull/109) 직후 main `b0e74f2d8b6f046f2bb00c9575dba579f48ee201`이 기준이다. [병합 검사](https://github.com/KINO-TEAM/kino/actions/runs/50983864285)가 통과했고 이 커밋은 CLEAN-01 기준 `515a1ef`에서 보고서와 완료 기록만 추가했다.

[app.css](../../apps/web/src/shared/styles/app.css)에서 옛 `lookup` 클래스가 필요한 규칙 8개(선택자 11개, 고유 선택자 10개)를 삭제했다. 제품 변경은 이 파일의 36줄 삭제가 전부다. 직접 의존성 제거는 0건이다. 인계는 `tasks/completed/CLEAN-02.json`에 남긴다.

## 삭제 근거

1. [#99](https://github.com/KINO-TEAM/kino/pull/99)에서 `className="sheet lookup edit-window"`와 `lookup__body`를 만들던 대화상자를 제거했다. 지금 [OrderListScreen](../../apps/web/src/pos/OrderListScreen.tsx)은 상세에 `section.order-inspector`를, 수정에 별도 창을 사용한다. [workspace.css](../../apps/web/src/pos/workspace.css)가 현재 상세와 영수증을 배치한다.
2. [main.tsx](../../apps/web/src/main.tsx)는 공통 스타일과 업무별 CSS를 정적으로 가져온다. 웹 소스의 TS·TSX에서 lookup을 포함하는 클래스는 상세 이동·정보·품목용 `lookup__nav`, `lookup__info`, `lookup__items`뿐이다. 세 이름은 각각 하나의 클래스다. 어느 것도 단독 클래스 `.lookup`에 매치되지 않는다. 템플릿 조합, 클래스 변경, DEV 전용 LocalSession, Vite 진입점과 저장소의 CI 경로에서도 구형 클래스를 붙이는 경로를 찾지 못했다. 같은 단어를 쓰는 비서 그래프 노드와 Python 테스트는 CSS 소비자가 아니다.
3. 삭제 전후 연습 화면에서 장부, 주문 상세 2건, 수정, 취소 후 대기창, 비서 창을 각각 열었다. 각 상태에서 `.lookup, .lookup__body`에 매치되는 요소가 0개였다. 상세에는 기존 세 클래스가 하나씩 존재했다. 이 검사는 아래 조건의 실제 브라우저에 한정한다.
4. 기준 파일에서 `.sheet.lookup` 또는 `.lookup `으로 시작하는 규칙 블록만 뺀 문자열이 수정본과 일치했다. `.lookup .receipt__pay`는 묶음 선택자와 별도 규칙 양쪽에 있었다. `.lookup__nav`와 `.owin__btn`이 함께 쓰는 hover 규칙, 공용 영수증·수정창·대기창 규칙은 보존했다.

| 측정 항목                                                 |        전 |        후 |    차이 |
| --------------------------------------------------------- | --------: | --------: | ------: |
| app.css 원본 B                                            |    56,758 |    55,928 |    −830 |
| dist CSS B                                                |   589,584 |   588,863 |    −721 |
| dist JS B                                                 |   588,966 |   588,966 |       0 |
| dist CSS의 `.sheet.lookup` / `.lookup .receipt` 문자열 수 |     3 / 8 |     0 / 0 | −3 / −8 |
| dist CSS의 nav / info / items 클래스명 수                 | 7 / 9 / 4 | 7 / 9 / 4 |       0 |
| dist JS의 `lookup__body` / `order-inspector` 문자열 수    |     0 / 1 |     0 / 1 |       0 |

바이트는 압축 전 파일 크기다. 각 빌드에 JS 하나, CSS 하나가 있다. 같은 입력의 CLEAN-01 기준 JS와 변경 후 JS는 파일 이름이 달라도 바이트 비교가 일치했다. 500 kB 초과 청크 경고는 양쪽에 존재한다. 이 카드의 빌드는 산출물 확인용이다. 전체 시간·메모리와 전후 효과는 CLEAN-04에서 같은 조건으로 다시 측정한다.

## 보존·보류

- [감사표의 직접 의존성](CLEAN-01.md)은 최초 기준과 매니페스트·잠금·호출부·설치 및 검사 진입점 차이가 없었다. 예를 들어 `httpx2`는 설치된 Starlette TestClient가 가져온다. 동적 도구와 빌드·테스트 의존성까지 고려해 삭제할 근거가 더 있는 패키지는 찾지 못했다. 두 잠금 파일과 모든 매니페스트를 유지한다.
- `stepper--` 크기 조합, 마스코트 자산, 타입 검사, AF-02 원본, 시뮬레이터·거래·계약·검증 이력은 그대로 둔다. 고객 검색과 문서·스킬의 통합 후보는 CLEAN-03에서 다시 확인한다.
- 저장소 밖의 배포 구성·실기기·실매장·운영 DB·실제 모델 품질은 확인하지 않았다. 연습 모드에서 주문 저장, 수금, 실제 주문 취소를 실행하지 않았다.

## 재현과 회귀

기준과 변경 트리 각각에서 잠금 설치 후 실행한다. 아래 포트는 기존 프로세스와 충돌하지 않는 로컬 포트로 바꿀 수 있다.

```sh
git show 0ebc834 -- apps/web/src/pos/OrderListScreen.tsx
git grep -n -F 'lookup' -- apps/web/src
git diff b0e74f2 -- apps/web/src/shared/styles/app.css
export PATH="$PWD/.tools/pnpm/node_modules/.bin:$PATH"
pnpm --filter @kino/web build
wc -c apps/web/src/shared/styles/app.css apps/web/dist/assets/*.js apps/web/dist/assets/*.css
pnpm --filter @kino/web exec vitest run src/pos/ledger/ledger.test.tsx src/pos/workspace-flow.test.tsx src/pos/order-edit-prices.test.tsx src/shared/api/mock/server.test.ts src/pos/local-order.test.tsx tests/kitchen-recovery.test.tsx
./kino tasks check
VITEST_MAX_WORKERS=2 ./kino check
(cd apps/web && ./node_modules/.bin/vite preview --host 127.0.0.1 --port 5148 --strictPort)
```

- Chrome 159.0.8154.113, Playwright 잠금 그룹, 1280×800, 밝은 테마, 모션 감소, Asia/Seoul 2026-12-18 18시 55분 고정, 연습 주문 32건. 새 프로필에서 `kino.pos.settings.v2`의 `textSize`를 normal, large, xlarge로 바꿔 각각 `/#orders`를 열었다. 페이지 요청은 해당 로컬 출처의 GET만 허용했다. [기존 smoke](../../harness/skills/kino-pos-e2e/smoke.py)는 포트만 5148로 바꿔 삭제 전후 모두 통과했다.
- 첫 행의 상세 버튼으로 32번을 열고 다음 31번과 이전 32번을 대조했다. 닫은 뒤 행에서 Space와 Escape로 열고 닫았다. 주문 행 클릭으로 수정창을 열고 긴 연습 메모를 입력한 뒤 수정 취소를 눌렀다. 대기창이 다시 활성화되고 재진입하면 원래 메모가 남았다. 비서 열기와 닫기도 통과했다.
- 첫 캡처 18쌍 중 4쌍이 달랐다. 한 쌍은 수정 메뉴 로딩 이전과 이후를 비교했다. 동일 웹 소스의 CLEAN-01 기준 빌드 사본(5149)과 변경 빌드(5148)에서 각각 로드한 CSS 파일을 확인하고, 32행과 글꼴, 수정 시 메뉴 타일이 표시된 뒤 450ms를 더 두어 재검사했다. 고객 영역과 입력란 일부를 가린 로컬 캡처만 사용했다.
- 재검사한 18쌍의 주요 요소 위치·크기·스크롤 범위·글자 크기와 배치 값이 일치했다. PNG 17쌍은 바이트가 같았다. 아주 큰 글자의 비서 창 한 쌍은 장부 영역 3픽셀에서 RGB 채널 차이가 최대 6이었다. 원인은 미확정이며 상세·수정 캡처는 세 크기 모두 일치했다. 아주 큰 글자에서 일부 버튼 문구가 두 줄인 기존 상태를 유지했다.
- 리뷰 후 CSS를 삭제하기 전의 같은 기준 빌드(5149)로 아주 큰 글자에서 새 브라우저를 4회 열었다. 위 여섯 화면의 배치 값은 매번 같았다. 비서 창을 재검사 때의 기준 캡처와 비교하면 차이는 차례로 0, 0, 3, 2픽셀이었다. 세 번째에는 (793, 146)에서 최대 채널 차이 6이 동일하게 나타났다. 기준 빌드만으로도 색상이 달라졌지만 나머지 두 위치 (226, 507), (224, 509)의 차이 1은 재현하지 못했다.
- 관련 웹 6개 파일 61건, 주문 수정·주방·재생 125건과 하위 20건(통합 1건 제외), AF-02 84건이 통과했다. S0-B 전체 PASS 85, FAIL 0, PENDING 43이다. 상세 회귀 명령과 기존 단가·주문 키 기준은 [CLEAN-01](CLEAN-01.md)에 있다. 부분 검사를 전체 수에 더하지 않는다.

## 복구

문제가 드러나면 이 카드에서 제거한 CSS 세 구간만 복구한다. 병합 뒤에는 별도 복구 PR에서 기준 파일과 후속 변경을 대조하고 현재 업무별 규칙을 보존한다. 위와 같은 화면·키보드 경로와 빌드·회귀를 다시 검사한다. 의존성이나 DB의 복구는 필요하지 않다.
