# CLEAN-03 · 고객 검색어와 개발 지침의 중복 정리

[#110](https://github.com/KINO-TEAM/kino/pull/110) 병합 직후 main `72358833642acd27ac535e7473067ca8834714b4`의 [검사](https://github.com/KINO-TEAM/kino/actions/runs/50988893005)와 [인계 기록](../../tasks/completed/CLEAN-02.json)을 확인했다. [첫 감사](CLEAN-01.md)의 통합 후보 세 건만 다뤘다.

## 변경 경로와 유지한 동작

- [손님 찾기 창](../../apps/web/src/pos/CustomerDialog.tsx)의 `parseQuery`와 [손님 목록](../../apps/web/src/pos/CustomerScreen.tsx)의 `load` 안에 있던 검색어 변환을 [parseCustomerQuery](../../apps/web/src/pos/customer-query.ts)로 모았다. 앞뒤 공백을 제거한 뒤 숫자·공백·하이픈으로만 구성되면 숫자만 남긴다. 혼합 문자열의 내부 공백과 하이픈, 번호의 앞자리 0은 유지한다. 기존 창의 `digits`와 `isNumber` 계산식도 그대로다.
- 목록은 빈 문자열도 조회한다. 찾기 창은 빈 입력과 네 자리 미만 번호를 조회하지 않는다. 두 화면의 150ms 타이머, 선택과 초기화, 전화 수신, 등록·저장은 기존 위치에 남겼다. 손님 API와 타입은 변경하지 않았다.
- [개발 문맥](../context/PROJECT.md)과 [현재 단계](../context/CURRENT.md)의 첫 문단에서 중복된 카드 순서를 [Agent First](../architecture/agent-first.md)로 연결했다. 양쪽에서 [ORCA 인계](../context/HANDOFF.md)도 바로 열린다. S1 보류와 최신 main 기준 예약을 유지했다. 실행 계획의 M6 순서에서 [정리 계획](../../tasks/cleanup.md)과 [도구 설계](../architecture/agent-tools.md)로 연결되는 링크를 직접 확인했다.
- [마일스톤 스킬](../../harness/skills/kino-milestone-runner/SKILL.md) 4단계에서 대기 상태별 의미와 조회 절차를 [공통 절차](../../tasks/milestones.md#진행-방법)로 연결했다. 해당 PR의 명시적 병합 지시, 대기 명령과 시간 제한, SHA 변경 시 CI·독립 리뷰 재확인, 중단 시 재조회, main 완료 기록 확인과 종료 조건은 스킬에 남겼다. 두 클라이언트의 상대 링크는 그대로다.

## 회귀 확인

[기존 고객 테스트](../../apps/web/src/pos/customer-write.test.tsx)에 7건을 더했다. 가상 시계 149ms까지 호출이 없고 150ms에 두 화면이 각각 기대한 인자를 보내는지, 조회 대상이 아니면 그대로 호출이 없는지 확인했다. 빈 값, 공백, 하이픈만 있는 값, 세 자리와 네 자리, 한글 이름, 혼합 문자를 비교했다. 이전 구현에서 7건 통과 후 목록이 숫자 변환을 건너뛰게 임시 변경하자 하이픈이 있는 3건이 실패했다. 원복과 통합 뒤 각각 7건이 통과했다.

별도 로컬 비교에서는 빈 문자열부터 길이 4까지 `0`, `1`, 하이픈, 공백, 탭, 줄 바꿈 없는 공백(U+00A0), `동`, `A`, 전각 `１`, `+`의 모든 조합 11,111건을 순회했다. 새 함수의 term을 기존 목록 식과, 숫자 추출과 번호 판정을 기존 창의 식과 대조해 일치했다.

```sh
export PATH="$PWD/.tools/pnpm/node_modules/.bin:$PATH"
pnpm --filter @kino/web build
pnpm --filter @kino/web exec vitest run src/pos/customer-write.test.tsx src/pos/phone/phone.test.tsx src/pos/ledger/ledger.test.tsx src/pos/workspace-flow.test.tsx src/pos/order-edit-prices.test.tsx src/shared/api/mock/server.test.ts src/pos/local-order.test.tsx tests/kitchen-recovery.test.tsx
.venv/bin/python -m pytest -q tests/test_shared_skills.py tests/test_tasks.py
./kino tasks check
VITEST_MAX_WORKERS=2 ./kino check
```

- `./kino check`에서 Python 1,047건과 하위 20건, 웹 24개 파일 159건이 통과했다. 기존 웹 152건에 고객 검색 7건이 추가됐다. 기본 로컬 검사는 `-m 'not integration'`으로 DB 통합 382건을 제외한다.
- 두 빌드의 `apps/web/dist/assets`에서 `wc -c`로 확인한 JS는 588,966 B에서 588,924 B로 42 B 줄었다. CSS는 양쪽 모두 588,863 B였다. CSS 두 파일은 `cmp`로 내용도 일치함을 확인했다. 기존 500 kB 초과 청크 경고는 양쪽에 있었다. 전체 비교는 CLEAN-04에서 진행한다.
- 두 빌드를 각각 로컬에서 제공해 잠금 그룹 pos-e2e의 Playwright로 Chrome 159.0.8154.113을 실행했다. 임시 스크립트는 로컬 GET만 허용했다. 1280×800, 연습 주문 32건, 2026-12-18 18시 55분 서울 고정, 새 프로필에서 `kino.pos.settings.v2`의 `textSize`를 normal, large, xlarge로 설정했다.
- 손님 관리에서 10명 → 이름 앞뒤 공백 포함 검색과 Enter 선택 → 혼합어 0명 → 하이픈만 입력해 10명 복귀 → 끝 네 자리에 공백과 하이픈을 넣어 1명을 확인했다. 손님 등록 창에서 세 자리 안내, 네 자리 결과, 이름 검색, 전체 번호 일치 시 상세 표시와 Escape 복귀를 확인했다. 크기마다 목록 4상태와 창 4상태에서 검색란·목록 또는 창·표시된 결과 등 주요 요소의 위치·크기·스크롤 범위·글자 크기를 비교했다. 총 24쌍의 측정값이 같았다. 픽셀 비교는 하지 않았다.
- 관련 웹 8개 파일 85건, 공유 스킬·작업표 48건 통과. Codex와 Claude Code에서 각각 17개 스킬 링크가 같은 원본을 가리켰다. [기존 회귀 명령](CLEAN-01.md#회귀-기준과-재현)의 주문 수정·주방·재생 125건 및 하위 20건(통합 1건 제외), AF-02 84건 통과. S0-B PASS 85, FAIL 0, PENDING 43. 전체 검사와 겹치는 결과는 합산하지 않는다.

## 보류와 복구

전화·작업 화면 테스트의 독립 초기화와 새 주문·수정의 서로 다른 견적 규칙은 유지했다. AF-02 대조군, 시뮬레이터, 공개 계약, 작업표, 기존 검증 이력과 외부 스킬은 바꾸지 않았다. 실기기·실매장·운영 DB·외부 서비스·실제 모델 품질은 미검증이다.

회귀 시 별도 복구 PR에서 두 화면의 이전 검색식과 호출부를 함께 복원한 뒤 참조가 사라진 공통 함수만 제거한다. 추가 테스트는 유지한다. 문서와 스킬은 각각 변경 전 첫 문단과 4단계를 기준으로 후속 수정에 맞춰 복구하고 링크와 검사를 다시 확인한다.
