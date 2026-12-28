# 구현 기준선

[기존 19건과 프레임워크 3개의 구현 근거](../tasks/internal-19.md)

현재 집계는 최신 main의 `./kino tasks context`와 `./kino tasks board --mvp`에서 확인한다. 아래 숫자는 각 기준 시점의 기록이다.

## 2026-12-28 · 현석의 필수 구현 19건

[다섯 운영 기준](decisions/ADR-036-store-followup.md)을 반영한 시점의 기록이다. [작업표](../tasks/README.md)에서 `./kino tasks board --split 현석`으로 각 카드의 독립 개발 결과, 공동 개발 조건, 미완료 선행과 실측을 확인한다.

| 독립 개발 상태 | 건수 | 해당 작업                                                                                                                    |
| -------------- | ---: | ---------------------------------------------------------------------------------------------------------------------------- |
| 반영           |   15 | RES-01, LOAD-01, CAT-03, INV-04, ORD-07, PRICE-01, PUSH-01, SYNC-01, POS-05, ORD-06, PAY-01, KDS-03, RCP-02, EXT-02, DESK-03 |
| 검토 중        |    1 | [FACT-01](https://github.com/KINO-TEAM/kino/pull/216) 공용 모델 검토                                                         |
| 공동 선행      |    3 | POS-04 매장 인증, ORD-05 복구 권한, WIRE-04 위임·구독                                                                        |
| 추가 개발      |    0 | 현재 합의된 범위에서 독립적으로 시작할 신규 구현                                                                             |

독립 개발 상태는 현재 범위를 기준으로 분류한다. 전체 완료에는 각 카드의 공동 개발 조건과 기존 완료 기준을 적용한다. LOAD-01은 기존 [ADR-035 Q13~15](decisions/ADR-035-store-actions.md)의 승인된 혼잡 제안·거절 억제 기준을 유지한다. 남아 있던 만료 기준은 오현석이 2026-12-28 [ADR-036 1번](https://github.com/KINO-TEAM/kino/blob/b0de795e4718969c0c91c179df0ecf2fdd87d5cc/docs/decisions/ADR-036-store-followup.md#decision)으로 승인했다. [결정 PR](https://github.com/KINO-TEAM/kino/pull/273)과 [구현 PR](https://github.com/KINO-TEAM/kino/pull/276)을 대조해 5초 갱신과 10초 만료를 완료 기준에 적고 정책 보류를 해제했다. KDS-03과 FACT-01이 남아 선행 대기로 바뀐다. 다른 보류와 담당자, 선행 관계, 완료 기록은 유지했다.

- [ORD-07](https://github.com/KINO-TEAM/kino/pull/274) · 할인 조건이 사라지거나 불명확하면 자동 계산을 보류한다. 실제 취소 저장과 환불은 별도로 확인한다.
- [INV-04](https://github.com/KINO-TEAM/kino/pull/275) · 마감 때 예상량·실측량·차이·누적 폐기량을 대조한다. 화면 입력은 실측 원장에 저장되지 않는다.
- [LOAD-01·RES-01](https://github.com/KINO-TEAM/kino/pull/276) · 혼잡 자료를 5초마다 확인하고 10초가 지나면 제안을 거둔다. 함께 조리하는 메뉴 중 가장 긴 시간에 혼잡 가산을 한 번 더해 제조 시점을 안내한다.
- [CAT-03](https://github.com/KINO-TEAM/kino/pull/277) · 영업 시작 품절 목록에서 선택한 항목을 다시 확인한다. 연습 매장은 판매 상태를 바꾸고 운영용 서비스는 승인 전 견적까지 제공한다.

## 이전 기준선

**2026-12-28 · 매장 운영 결정에 따른 독립 개발** · [26개 결정](decisions/ADR-035-store-actions.md)을 [#265](https://github.com/KINO-TEAM/kino/pull/265)로 병합한 뒤 아래 기능을 반영했다. 현석 필수 구현 19건 중 15건에 병합 근거가 있다. 기존 12건에 CAT-03·POS-05·DESK-03이 추가됐다. 진행 1건과 보류 18건의 상태는 유지했다. 운영 권한과 기기 연결을 포함한 [완료 기준](mvp-acceptance.md)은 별도로 확인한다.

- [외부 주문과 준비 통지](https://github.com/KINO-TEAM/kino/pull/266) · EXT-02·SYNC-01에서 먼저 온 취소를 대조하고 조리 단계별로 확인할 일을 나눈다. 승인된 채널의 실제 수신과 발송 결과 대조가 남았다.
- [혼잡과 예약](https://github.com/KINO-TEAM/kino/pull/267) · LOAD-01·RES-01·PUSH-01에 판수별 제안, 예약 전 알림과 제조 시점 안내를 추가했다. 화면 확인과 기기 수신은 따로 기록하며 기기 간 알림 동기화는 남았다.
- [주문·주방·수금](https://github.com/KINO-TEAM/kino/pull/268) · ORD-06·07, KDS-03, PAY-01에서 주방 확인, 수금 보전 교체, 취소 차액과 반환 확인액을 구분한다. 할인 주문의 부분 취소는 금액 계산까지 지원한다. 실제 저장과 환불 결과 연결은 남았다.
- [재고와 전표](https://github.com/KINO-TEAM/kino/pull/269) · INV-04·RCP-02에서 실측과 폐기 보류 이력을 남기고 사본별 표시와 재출력을 제한한다. 보정 쓰기는 기본으로 꺼져 있다. 호환 조회 배포, 점주 화면과 실제 출력 확인이 필요하다.
- [가격과 품절](https://github.com/KINO-TEAM/kino/pull/270) · PRICE-01·CAT-03에서 판매처·크기별 재견적과 판매 재개 확인을 지원한다. 연습 화면의 기한은 화면을 닫으면 사라진다. 실제 변경 승인, 기한 저장과 채널 전송은 남았다.
- [단절과 창 전환](https://github.com/KINO-TEAM/kino/pull/271) · POS-05는 등록 세션에서 마지막 메뉴를 표시하고 자동 접수를 막는다. DESK-03은 연습 환경에서 소유 창과 주문 개정을 다시 확인한다. 재시작 후 암호화 초안 복구와 운영 위임 연결은 남았다.

POS-04는 마감 조회 인증, ORD-05는 접수 키 복구, WIRE-04는 위임과 구독 철회가 남았다. [FACT-01 초안](https://github.com/KINO-TEAM/kino/pull/216)은 공용 응답 검토를 기다린다.

**2026-12-28 · 현석 필수 구현 19건의 남은 조건** · [작업표 집계 변경](https://github.com/KINO-TEAM/kino/pull/262) 이후 [주문 이력 조회](https://github.com/KINO-TEAM/kino/pull/263)까지 반영한 시점이다. 진행 1건과 보류 18건 중 12건에 병합한 기능과 남은 조건을 기록했다. 같은 카드의 여러 PR은 한 번만 센다. 12건은 완료 수나 진척률을 뜻하지 않는다.

- **주문과 수금 4건** · ORD-06·07은 변경·취소 당시 금액과 수량을, RCP-02는 발급 당시 결과와 기기 결과를 구분한다. [PAY-01](https://github.com/KINO-TEAM/kino/pull/260)은 수금 정정 내역과 잔액을 보여 준다. 점주 승인, 응답 유실 후 복구와 기기 권한 연결은 남아 있다.
- **주방과 알림 5건** · EXT-02의 원주문 대조, KDS-03의 직원 완료 기록, SYNC-01의 준비 통지, RES-01·PUSH-01의 예약과 수신 상태를 조회할 수 있다. 채널별 중복 처리, 조리 중 변경 확인과 인계, 전송·철회 정책이 남아 있다.
- **가격과 영업일 운영 3건** · [PRICE-01](https://github.com/KINO-TEAM/kino/pull/259)은 직전 견적과 비교한다. [INV-04·LOAD-01](https://github.com/KINO-TEAM/kino/pull/261)은 미확인 판수와 재고 검토 대상을 구분한다. 가격 반영 권한, 원장 처리와 점주 혼잡 기준이 남아 있다.
- **나머지 7건** · POS-04·05와 ORD-05는 인증·복구 정보 보존 범위, CAT-03은 관리자 계정과 PIN, DESK-03·WIRE-04는 창 소유권과 위임·구독 범위를 먼저 합의한다. [FACT-01 초안](https://github.com/KINO-TEAM/kino/pull/216)은 성근의 공용 응답 검토를 기다린다. 이번에 PR 근거를 붙이지 않은 카드에도 기존 코드가 있다.

**2026-12-28 · 현석 담당 6건의 부분 구현** · [#254](https://github.com/KINO-TEAM/kino/pull/254)부터 [#257](https://github.com/KINO-TEAM/kino/pull/257)까지의 병합 결과를 기준으로 한다. 기존 담당·보류·선행 조건을 유지한다. [MVP 완료 판정](mvp-acceptance.md)에 따라 실제 매장과 연결하기 전에는 완료로 집계하지 않는다.

- [외부 주문·전표](https://github.com/KINO-TEAM/kino/pull/254)에서 [합성 수신함](contracts/inbox-recovery.md)은 원주문 ID를 대조하고, 발급 원장은 사본별 원본·정정·재출력을 구분한다. EXT-02의 실채널 영속 연결과 RCP-02의 기기 결과 대조가 남았다.
- [피자 가격](https://github.com/KINO-TEAM/kino/pull/255)은 선택한 피자의 인상 전후 금액을 보여 준다. PRICE-01의 승인·반영과 이력 저장은 보류한다.
- [오늘의 운영](https://github.com/KINO-TEAM/kino/pull/256)에서 등록된 점주 POS는 영업일별 재료 예약·사용 추정량과 누락·폐기 검토 건수를 조회한다. INV-04는 직원 완료 미확인과 폐기 검토 구분, 재료 중복 소비 방지와 원장 대조가 남았다. 현장에서는 실측과 추정량을 대조한다. LOAD-01은 점주 기준을 확정해야 한다. 혼잡 제안은 초기 상태에서 꺼져 있다.
- [등록 POS 주문 상세](contracts/store-observation.md)는 RES-01의 알림 등록 전 예약 목록과 예약 등록·변경·취소, RCP-02의 발급 기록을 지원한다. 인증 호스트 연결과 별도 전표 조회 권한이 필요하다. 예약 저장으로 알림 발송이나 제조 시작을 판단하지 않는다.

**2026-12-27 · [#252 반영 기준](https://github.com/KINO-TEAM/kino/commit/8cbb3f0ca21744b4e532752feabb58d0f616b8e0)** · 완료 기록은 팀 102/161, 현석 89/128, 성근 13/33이다. 현석 39건에는 보류 38건과 FACT-01이 포함된다. 성근은 미완료 20건이다. [업무별 코드 근거와 남은 연결](mvp-acceptance.md)을 기준으로 보고 이후 수치는 `./kino tasks board --mvp`로 다시 계산한다.

- #249의 선택 DB 이관, #250의 내부 근거 조회, #251의 기기용 주방 화면, #252의 기기 인증과 매장 서버 조립은 병합됐다. 실제 배포나 외부 주문·결제·푸시 성공은 이 결과에서 추론하지 않는다.
- [#216](https://github.com/KINO-TEAM/kino/pull/216)은 공유 계약 검토, [#127](https://github.com/KINO-TEAM/kino/pull/127)은 Windows 실기 대기다. 기준 시점에는 둘 다 초안이다.

## 이전 계획 시점별 기록

**#212 계획 적용 시** · 팀 99/161, 현석 86/128. [분리한 사전 검증 4건](roadmap.md#현석의-잔여-작업과-검증) 중 DATA-01과 FACT-01은 서로 독립적이다. 원래 38건은 보류를 유지한다. 현재 예약은 최신 main의 작업표에서 확인한다.

**가상 매장 감사 후 기준** · [main f2699bc](https://github.com/KINO-TEAM/kino/commit/f2699bc5d23dcabe21eb092b12cac307bca00c92)에서 팀 99/157, 현석 86/124다. 가상 44건과 #198~#211 보완은 병합됐다. [남은 38건](architecture/domain-state.md#현석-38건-대조표)은 모두 보류 중이다. 프레임워크 검증과 실환경 결과는 별도다. 현재 값은 `./kino tasks context`로 확인한다.

[현석의 47건 분리와 가상 개발 44건](virtual-store-plan.md) · [ORCA 실행 지시문](context/HANDOFF.md). 실제 진행률은 최신 main의 작업표에서 확인한다.

**데모 분리 직전 기준** · main `61cfbe8`에서 팀 52/111건, 현석 39/72건 완료. [현석 33건과 데모 분리](pos-demo-plan.md) 이후 [클라우드 비서 연결과 담당별 진행 순서](context/HANDOFF.md)를 확인한다. 현재 완료 수는 `./kino tasks context`로 확인한다.

## 이전 병렬 개발 기준

2026-12-25 [main 0f35e8e](https://github.com/KINO-TEAM/kino/commit/0f35e8e58bf475c53ade49a986476389191a65cb)에서 완료 41/106을 확인했다. [AF-03](../tasks/completed/AF-03.json)과 [BASE-09](../tasks/completed/BASE-09.json)는 완료됐다. [ADR-026](decisions/ADR-026-parallel-development.md)에서 EVAL-01의 채점 기반을 EVAL-00으로 분리해 계획은 41/107이 됐다. 완료한 작업을 취소하지 않았다. 최신 수치는 `./kino tasks context`로 확인한다.

[점주·주방 연습 앱](../apps/web/companion.md)은 브라우저에서 합성 주문을 공유한다. [Electron 초안 #127](https://github.com/KINO-TEAM/kino/pull/127)은 macOS 개발 시험까지 진행했다. Windows 실기·실푸시·실주문은 미검증이다.

## 이전 진행 기록

2026-12-22 [main 90c7ac4](https://github.com/KINO-TEAM/kino/commit/90c7ac4df5fd24c20feebcc60048b7d69d621248) 기준 85건 중 38건 완료(M6 8/20). [AF-02](../tasks/completed/AF-02.json)와 [CLEAN-04](../tasks/completed/CLEAN-04.json)까지 병합했다. [AFT-01](architecture/agent-tools.md)의 B안은 후속 구현 계획이며 완료 기록을 추가하지 않는다. 최신 상태는 `./kino tasks board`로 확인한다.

## 이전 기준선

2026-12-22 [main e84eee4](https://github.com/KINO-TEAM/kino/commit/e84eee4695d393f2e6efcf5b983dc73ad7881788) 기준 80건 중 33건 완료. 이후 CLEAN 네 건과 AFT-01이 작업표에 추가됐다.

2026-12-22 [main 0ebc834](https://github.com/KINO-TEAM/kino/commit/0ebc834fa0532f2c5db06d90f2f945d1578c98c7)에서 작업표 77건 중 완료 기록은 32건이다. 앞선 30건에 [AWS-01](../tasks/completed/AWS-01.json)과 [DISC-01](../tasks/completed/DISC-01.json)이 추가됐다. [S0-A #96](https://github.com/KINO-TEAM/kino/pull/96)과 [S0-B #98](https://github.com/KINO-TEAM/kino/pull/98)은 병합된 합성 검증이다. 카드를 추가로 세거나 실매장 성과로 환산하지 않는다. 최신 상태는 `./kino tasks board`로 다시 확인한다.

2026-12-20 [후속 계획](roadmap.md) 기준 M1~M5의 완료 기록은 30건이다. [검증 보고](verification.md)는 합성 예행까지 다룬다. M6~M9는 계획 단계다.

2026-12-19 [main 2e5f64b](https://github.com/KINO-TEAM/kino/commit/2e5f64b)에서 확인한 도입 전 상태다. 이후 진행은 최신 main의 `./kino tasks board`와 [열린 PR](https://github.com/KINO-TEAM/kino/pulls)에서 확인한다. 새 작업표의 완료 수는 과거 PR을 포함하지 않는다.

| 범위           | 병합 근거                                                                                                                                                                                                                                                                 | 아직 남은 일                                                                                                           |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| 서버·공통 기반 | [#22](https://github.com/KINO-TEAM/kino/pull/22), [#25](https://github.com/KINO-TEAM/kino/pull/25), [#30](https://github.com/KINO-TEAM/kino/pull/30)에서 DB 연결, 개발 인증·매장 격리, 공통 쓰기를 추가했다.                                                              | 공통 오류·추적 ID, 생성 CI, 운영 인증 결정                                                                             |
| 메뉴·주문      | [#19](https://github.com/KINO-TEAM/kino/pull/19)·[#20](https://github.com/KINO-TEAM/kino/pull/20)의 설계와 [#35](https://github.com/KINO-TEAM/kino/pull/35)·[#36](https://github.com/KINO-TEAM/kino/pull/36)·[#37](https://github.com/KINO-TEAM/kino/pull/37)의 계약 작업 | 도메인 테이블, REST 경로와 저장소, 생성 클라이언트                                                                     |
| POS            | [#24](https://github.com/KINO-TEAM/kino/pull/24), [#29](https://github.com/KINO-TEAM/kino/pull/29), [#31](https://github.com/KINO-TEAM/kino/pull/31), [#34](https://github.com/KINO-TEAM/kino/pull/34)의 연습 화면과 주문 편집·가격 보존                                  | 실 DB 연결, 재접속과 장애 회귀 검증                                                                                    |
| 개발 도구·비서 | [#33](https://github.com/KINO-TEAM/kino/pull/33)의 공유 스킬과 POS의 비서 UI                                                                                                                                                                                              | [#32](https://github.com/KINO-TEAM/kino/pull/32) 설계는 기준일에 검토 중이다. LangGraph 실행과 도구 승인은 미검증이다. |

[#21](https://github.com/KINO-TEAM/kino/pull/21)은 이전 인계 제안이다. 이후 병합 근거를 우선한다. [M1의 첫 두 작업](roadmap.md)을 시작하기 전의 기록이다.
