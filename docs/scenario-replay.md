# S0-B 합성 하루 변형 재생

[하루 재생](day-replay.md)의 demo 매장과 가상시계를 쓴다. 저장소 루트의 Python 3.12 환경에서 실행한다. 외부 연결이나 DB 없이 한 번에 한 조건만 바꾼다.

```sh
python -m fixtures.scenario_replay --list
python -m fixtures.scenario_replay
python -m fixtures.scenario_replay --scenario day --fault delay --seed 42
python -m fixtures.scenario_replay --fault delay --at 19:02
python -m fixtures.scenario_replay --scenario helper
python -m fixtures.scenario_replay --scenario helper --at 19:01
python -m fixtures.scenario_replay --all
python -m fixtures.scenario_replay --all --at 19:00
```

기본값은 day, none, seed 42다. 정수 seed는 재현용 표시이며 난수는 쓰지 않는다. 목록의 각 scenario와 fault를 그대로 지정하면 해당 조합의 수기 비교 시점을 모두 실행한다. --all은 모든 호환 조합을 실행한다. --at은 2026-12-18 10:00부터 다음 날 00:10까지 Asia/Seoul 조회 시각을 HH:MM으로 고정한다. 자정 이후는 다음 날짜다. weekend는 12월 19일 토요일을 기준으로 같은 시간 범위를 재생한다. as_of는 날짜와 시간대를 포함한 실제 기준 시각이다.

## 조합

day만 다음 장애를 하나씩 받는다. 다른 시나리오는 none만 받는다.

- none 기본 하루, duplicate 동일 사건 재전송, new_id 다른 ID 재전송
- reverse 역순, delay 완료 지연, version_gap 개정 누락, version_conflict 동일 개정 충돌
- uncommitted 미커밋, missing_event 사건 누락, missing_order 주문 누락
- disconnect 단절, restart 재시작과 합성 재동기화, other_store 타 매장 동일 번호, midnight 자정 경계

매장 시나리오는 다음 입력을 비교한다.

- flow-a, flow-b, flow-c는 19시 같은 10판에 이르는 접수 증가, 완료 증가, 취소 경로다.
- kitchen-one, kitchen-two, shared, helper는 주방 1명·2명, 홀 겸임, 보조 합류다. weekday와 weekend는 평일 저녁과 주말 점심이다.
- clear, rain, humidity는 맑음, 비, 습도 변화다.
- requested, unassigned, assigned, platform, dispatch-unknown은 배달 요청, 미배정 확인, 배정 완료, 플랫폼 자체배달, 미확인이다.
- dough-count, depletion, batch, ripening, thin, receipt는 반죽 실사, 예상 소진, 추가 반죽, 숙성 미확인, 씬 주문, 입고 미확인이다.
- visit은 T2의 V12 퇴점과 V13 시작 뒤 이전 정리 신호가 다시 도착하는 사례다.
- history, small, today, offline, zero, staff-change는 8일 표본, 소표본, 오늘 포함, 단절, 확인된 0건, 인원 변경이다.

## 재현 기준

아래 판수·시각과 보류 항목은 합성 시험의 가정이다. 유사일 표본의 포함·제외, 결제 근거와 방문 처리, 반죽 환산에는 운영 정책 결정을 내리지 않는다. [미결정 목록](decisions/open-questions.md)의 D02·D03·D07·D11·D13과 [통합 상태 설계](decisions/ADR-018-integrated-store-state.md)의 경계를 유지한다.

| 흐름   | 18:50 | 18:55 | 19:00 | 10분간 접수 / 완료 / 취소 |
| ------ | ----- | ----- | ----- | ------------------------- |
| flow-a | 6     | 9     | 10    | 7 / 3 / 0                 |
| flow-b | 14    | 12    | 10    | 3 / 7 / 0                 |
| flow-c | 14    | 12    | 10    | 0 / 0 / 4                 |

흐름별 각 주문은 한 판이다. 중간 시점의 취소 2건은 합성 가정이다. delay에서는 18:54에 발생한 41번 완료가 19:02에 보인다. 19:00에 11판, 19:02에 10판이며 19:00을 다시 조회해도 11판이다. completeness는 유효한 빈 목록 동기화가 있을 때만 empty_sync다. 나머지 unknown은 수집 범위 전체를 확정할 수 없다는 뜻이다. missing_order에서 관측된 판수를 계산해도 빠진 주문 자체는 검출할 수 없다. disconnect의 PASS는 단절 직전까지 받은 입력과 판수만 확인한다. 단절 감지와 오래된 정보 표시는 S1 이후에 검증한다.

visit의 visit_orders는 2번 테이블의 방문과 주문을 연결한 입력 기록이다. sides는 이 사례의 추가 주문 수량이다. V12 정리 신호 재전송 뒤 V13 유지와 결제 UNKNOWN, 피자 0판일 때 사이드 1개 대기 여부는 후속 상태 검증 대상이다. thin은 별도의 합성 메뉴로 한 판만 세고 반죽 환산은 하지 않는다. history의 같은 요일 8일 표본은 4, 4, 4, 6, 6, 8, 8, 9판이다. 중앙값 6판과 today의 당일 제외는 S4의 기대 행동이다.

## JSON 읽기

원본에서 분리한 전달 사본 중 demo 소속이며 커밋이 확인되고 발생·커밋·관측 시각이 모두 조회 시각 이하인 자료만 계산에 쓴다. 기존 재생기의 결과 actual을 별도 수기 expected와 비교한다. orders와 events는 관련 주문 번호와 수신 사건 ID다. day의 주문 번호는 미완료 기준이다. 중복 수신은 사건 목록에 남을 수 있다. 각 행에는 scenario, version, seed, at, fault와 단독 재현 command가 있다.

counts의 PASS는 관측값 일치, FAIL은 불일치다. PENDING은 수기 기준이 없는 행(예를 들어 helper 19:01), 각 행의 pending 행동 수, 보고서 공통 pending 8단계를 합산한다. 따라서 한 시점에 입력 일치와 판단 보류가 함께 있을 수 있다. 실행 건수와 검증 커밋은 PR 본문에 기록한다. 누락된 주문 탐지, 실매장 격리, 실제 복구나 State Engine 판단을 검증하지 않는다.

compared는 PASS와 FAIL의 합이다. 0이면 시점 조회만 수행했고 기대값과 비교한 행이 없다. 자동 검증에서는 종료 코드와 compared를 함께 확인한다. pending_counts는 기준이 없는 행(rows), 사례별 미구현 행동(actions), 공통 미구현 단계(stages)로 나뉜다. 사례별 행동은 마지막 체크포인트부터 표시한다. 전체 실행에서는 재시작 등 여러 시점을 가진 사례도 각 행동을 한 번만 센다.

inputs와 first_order_weekday_hour는 해당 시각에 전달된 입력과 첫 주문의 요일·시각을 확인한다. 피크 여부나 업무 판단 정확도는 평가하지 않는다.

[단계별 설계](context/STATE.md)에 따라 S1은 출처와 유효 범위, S2는 현재값, S3는 변화량, S4는 유사일 비교, S5는 위험과 회복 판단, S6은 저장·전달·복구, S7은 권한별 최소 문맥, S8은 전체 경로 평가를 담당할 예정이다. 모두 미구현으로 표시한다.

## 고의 오답과 회귀

```sh
python -m fixtures.scenario_replay --fault delay --wrong
python -m fixtures.scenario_replay --scenario day --fault delay --at 19:00 --seed 42 --wrong
python -m pytest -q tests/test_scenario_replay.py tests/test_replay_faults.py tests/test_store_scenarios.py
python -m pytest -q tests/test_day_replay.py tests/test_pizza_replay.py tests/test_kitchen_projection.py packages/business-core/tests/orders/test_pizza_replay_contract*.py
```

delay 전용 --wrong은 비교용 기대 합계만 [999, 999, 999]로 교체한다. 여러 날을 비교할 때 최초 오류는 first_mismatch_as_of의 날짜까지 고려한다. first_mismatch_command로 해당 조합과 시각을 바로 재현할 수 있다. 첫 실행의 first_mismatch는 19:00이며 해당 FAIL 행의 command가 두 번째 명령이다. 정상과 보류만 있으면 종료 코드 0과 first_mismatch null, 불일치는 1, 잘못된 조합이나 시각은 2다.
