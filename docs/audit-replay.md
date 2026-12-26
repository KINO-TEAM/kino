# 합성 주문 취소와 시점별 재생 검증

## 취소 사건과 대기 번호

[취소 집계](../packages/business-core/src/restaurant/orders/cancellation.py)는 동일 매장·주문·변경 전 주문 개정을 한 사건으로 본다. 같은 개정에서 한 번만 취소가 커밋되고 결과 개정은 하나 증가한다는 가상 주문 규칙에 따른다. 같은 사건의 재전달은 한 번만 더한다. 형식이나 개정 순서 검증에 실패해도 같은 충돌 코드로 중지한다. 동일 식별자의 행위자, 취소 요청, 결과, 금액 또는 귀속일이 서로 다르면 `CANCELLATION_CONFLICT`로 집계를 중지한다. 다른 매장의 사건은 집계 전에 제외한다. 부분 취소 허용이나 귀속일 결정은 이 집계에서 하지 않는다.

[피자 재생](../fixtures/pizza_replay.py)에서 취소 이력은 남기되, 대기 번호와 건수에는 확인된 잔여 피자가 있는 미완료·재확인 주문만 넣는다. 사이드만 남은 경우, 전량 취소·잔량 0·최신 개정 완료는 제외한다. 분류할 수 없는 품목이나 상충한 근거가 있으면 합계를 확정하지 않는다. 미분류 품목만 남은 주문은 확정 대기 번호에 넣지 않고 미분류와 원주문 근거에 보존한다. 수신한 주문의 시각 형식이 잘못돼도 두 경로 모두 합계를 보류한다. [하루 재생](../fixtures/day_replay.py)과 [장애 재생](../fixtures/replay_faults.py)이 같은 대기 번호를 사용한다.

- 53번의 완료를 빼고 19시 01분 취소를 두 번 전달하면 9건과 44~52번이 남는다. 19시 15분과 다음 날 00시 10분은 0건이며 목록은 비어 있다. 23시 58분은 100번 한 건이다.
- 같은 −7,000원 취소를 두 번 전달하면 −7,000원이다. 다음 개정의 별도 취소는 그 사건의 귀속일로 집계한다.

## 시간 순서와 비용

한 시점 조회는 기존 `snapshot(deliveries, at, store)`을 사용한다. 여러 시점은 `snapshots(deliveries, times, store)`에 시간대가 있는 시각을 오름차순으로 넘긴다. 수신 전에는 신호 내용을 읽지 않고, 사건 시각과 커밋 시각도 모두 지난 후에 반영한다. 접수 시각이 미래인 주문은 해당 시각에 재검사한다. 시계를 되돌리는 경우 새 재생을 시작한다.

기본 하루의 100건을 재생하면 주문별 검사 횟수가 10,247회에서 200회로 줄었다. 신규 근거가 들어온 주문을 다시 계산하고 대기 번호·접수 시각·판수를 갱신한다. 번호와 접수 시각을 정렬된 목록으로 보관하므로 목록 중간의 삽입·삭제에는 원소 이동이 든다. 매 시점 모든 대기 번호를 출력하는 비용도 남는다.

## 로컬 측정

매 분 가상 피자 한 건을 접수하고, N건에 대해 N개 시점의 번호와 합계를 반환했다. 입력 작성과 결과 비교를 제외한 3회 실행의 중앙값이다. 같은 Mac에서도 동시 작업 부하에 따라 바뀌며 실매장 처리량을 나타내지 않는다. 단건 조회는 매번 상태를 재구성한다. 빈 신호나 최초 개정 하나만 있으면 버전 목록을 만들지 않고 바로 검사한다. 표는 기준 버전과 두 경로를 같은 프로세스에서 순서를 바꿔 세 번씩 실행한 중앙값이다. 하루 전체를 실행하는 `run()`은 증분 경로를 사용한다.

| 접수 건수와 시점 수 | 변경 전 `40f37ca` 단건 반복 | 변경 후 단건 반복 | 변경 후 증분 재생 |
| ------------------- | --------------------------: | ----------------: | ----------------: |
| 100                 |                   30.459 ms |         27.799 ms |          0.685 ms |
| 200                 |                  125.881 ms |        113.272 ms |          1.549 ms |
| 400                 |                  585.478 ms |        541.685 ms |          3.800 ms |

아래 명령을 두 버전의 저장소 루트에서 각각 실행한다. 변경 후에는 같은 입력으로 두 경로의 모든 결과가 일치하는지도 검사한다.

```sh
.venv/bin/python - <<'PY'
from statistics import median
from timeit import repeat
from fixtures import day_replay as d, pizza_replay as p

for n in (100, 200, 400):
    rows = [p.placed(str(i), i, n-i, [(p.R, "R", 1, ())]) for i in range(1, n+1)]
    deliveries = d.deliver(rows)
    times = [r.at for r in rows]
    def single():
        return [d.snapshot(deliveries, t) for t in times]
    def batch():
        return list(d.snapshots(deliveries, times))
    for run in ([single, batch] if hasattr(d, "snapshots") else [single]):
        assert run() == single()
        print(n, run.__name__, round(1000*median(repeat(run, number=1, repeat=3)), 3), "ms")
PY
```

변경 후 회귀 검사는 아래 명령으로 실행한다.

```sh
.venv/bin/python -m pytest -q -m 'not integration' tests/test_cancel_totals.py tests/test_*replay*.py tests/test_kitchen_projection.py tests/test_store_scenarios.py packages/business-core/tests/orders
```
