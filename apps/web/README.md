# Kino 웹 화면 (`@kino/web`)

POS·KDS·사장님 폰 화면을 담는 반응형 웹 앱 하나다([레포 폴더 구조](../../docs/architecture/repo-layout.md)). 지금은 **POS 주문 화면 MVP**만 있다.

- 흐름: 메뉴 고르기 → 옵션 고르기 → 장바구니 담기 → 주문 접수 → 주문 목록·상세
- 데이터: 피자뉴스 개발용 시드([`fixtures/seed/pizzanews-menu.json`](../../fixtures/seed/README.md))
- 백엔드: 가짜(Mock). 새로고침하면 주문이 사라진다. 화면 상단에 "연습 모드"로 표시한다.

## 실행

```bash
./kino bootstrap
node .tools/pnpm/node_modules/pnpm/bin/pnpm.cjs run web:dev   # http://127.0.0.1:5173
```

`./kino check`가 이 앱의 타입 검사와 테스트(`pnpm --filter @kino/web run check`)를 함께 돈다.

## 폴더

```text
src/
├── App.tsx               상단 바·화면 전환
├── pos/                  POS 주문 화면 (OrderScreen, OptionSheet, OrderListScreen, cart)
└── shared/
    ├── api/types.ts      계약 초안 타입(임시 수기, D08 뒤 생성물로 교체)
    ├── api/client.ts     계약 경로를 부르는 HTTP 클라이언트. fetch만 바꾸면 실제 서버로
    ├── api/mock/         가짜 백엔드(Mock). 실제 API가 붙으면 지운다
    ├── styles/tokens.css SEED 위에 덮어쓰는 KINO 토큰(브랜드 색·밀도·글자 크기)
    └── Logo.tsx          KINO 로고 시안
```

## 규칙

- 화면은 가격·합계·옵션 검사를 하지 않는다. 장바구니는 "무엇을 몇 개"만 들고, 금액은 서버의 주문 미리 계산(`POST .../orders/quote`, [계약 3-2절](../../docs/contracts/menu-orders-v1-draft.md))이 준 값을 그대로 쓴다. 규칙이 서버(그리고 MCP)와 한 곳에 있어야 하기 때문이다.
- 옵션 화면이 "최대 N개를 넘게 누르지 못하게" 막는 것은 누르기 편하게 하는 표시일 뿐이다. 옳고 그름은 서버가 정하고, 서버 오류 문장을 그대로 보여 준다.
- 주문 접수는 `Idempotency-Key`를 보낸다. 연결이 끊긴 뒤 같은 장바구니로 다시 누르면 같은 키를 다시 써서 두 번 저장되지 않는다. 품절 등으로 실패한 뒤 장바구니·주문 정보를 고치면 요청 본문이 달라지므로 새 키를 만든다(같은 키에 다른 본문은 서버가 거부한다, [계약 1절](../../docs/contracts/menu-orders-v1-draft.md)).
- Mock(`shared/api/mock/`)은 화면 확인용이다. 금액 규칙의 정본은 `packages/business-core`의 orders 도메인이고, Mock 계산은 그것을 흉내 낼 뿐이다. 화면 코드는 Mock을 import하지 않는다(`main.tsx`에서 주입).
- 실제 Core API로 바꾸기: `main.tsx`에서 `fetch`를 `window.fetch`로, `baseUrl`·`storeId`·`token`을 실제 값으로 바꾼다. 인증·매장 문맥은 access 모듈과 [D06](../../docs/decisions/open-questions.md) 뒤에 정한다.
- 부품은 SEED(`@seed-design/react`), 글꼴은 Pretendard([ADR-007](../../docs/decisions/ADR-007-ui-library-font.md)). 배치는 [kino-pos-screen](../../harness/skills/pos-screen/SKILL.md)(타일 격자·주문서·현황 표), 색·간격은 SEED 변수와 `tokens.css`만 쓴다([kino-ui-style](../../harness/skills/ui-style/SKILL.md)). 브랜드 색은 로고 시안 임시값이고 확정은 [D12](../../docs/decisions/open-questions.md)다.
- 글자 크기(보통·크게·아주 크게)는 위 막대에서 바꾸고 기기에만 저장한다. SEED `--seed-font-size-multiplier`와 실제 상품 영역의 크기에 따라 열과 행 수를 조절한다.
- 전체 메뉴 검색은 품절 숨김 설정을 반영한 모든 분류에서 메뉴 이름을 찾는다. 검색어를 지우면 기존 분류로 돌아가며, 분류를 누르면 검색을 종료한다. 옵션 표시는 옵션 그룹이 있다는 뜻이다. 필수 여부는 옵션 창에서 확인한다.
- 주문 목록은 첫 메뉴의 수량과 옵션 요약, 나머지 메뉴의 합산 수량을 표시한다. 전체 메뉴와 추가 금액은 상세에서 확인한다. 하단 합계는 현재 필터에 해당하는 서버 요약을 쓴다.
