# AFT-01 · 합성 조회 세 개의 비동기 실행

> [ADR-038](../decisions/ADR-038-openclaw.md) 이후 기본 실행기는 OpenClaw다. 이 문서의 LangChain·LangGraph 경로는 비교용으로 보존한다.

## 구현 전 배치 대조와 PR 계획

[#113](https://github.com/KINO-TEAM/kino/pull/113) 병합 기준 `0cbbb92`의 [설계](agent-tools.md)와 예약 직후 `fdbe792`의 트리를 대조했다. 기존 `agent_runtime`에는 패키지 진입점과 `assistant.py`, `assistant_reads.py`, `intent.py`, `sold_out.py`만 있다. AF-02의 두 모듈과 `harness/evaluations/test_af02.py`는 그대로 둔다. 기존 진입점에서 새 경로를 불러오지 않는다.

1. `harness/evaluations/test_aft01_contracts.py`와 `test_aft01_async.py`에서 격리·권한·잘못된 계약·교체와 시간·경합 실패를 먼저 확인한다.
2. `context/snapshot.py`는 불변 요청과 HostGuard, `context/provider.py`는 관측 계약을 정의한다. context는 실행기와 비서를 가져오지 않는다. `tools/registry.py`와 `tools/executor.py`는 context에 의존해 세 조회의 등록과 입출력·권한·시도 수를 검사한다.
3. `adapters/screen.py`는 합성 화면과 현재 권한 검사, `adapters/reads.py`는 기존 세 조회 변환을 맡는다. 새 경로에서는 reads만 `assistant_reads`를 가져온다. 어댑터에서 orchestration을 참조하지 않는다.
4. `orchestration/bootstrap.py`에서만 구체 어댑터를 선택한다. `orchestration/runtime.py`는 주입된 계약을 사용해 단일 비동기 그래프와 요청별 취소·기한을 관리한다. 모델에는 허용한 힌트와 검증한 근거만 건넨다. AF-02 독립 로딩과 회귀, 두 매장, 역순 완료와 늦은 결과 폐기를 검증한다.

## 재현과 관측

저장소 루트에서 `./kino bootstrap` 후 다음 검사를 실행한다. Python 3.12.16에서 기존 잠금의 패키지와 버전을 유지했다. 직접 의존성은 LangChain 1.7.1, langchain-core 1.9.5, LangGraph 1.3.5, LangSmith 0.18.0, Pydantic 2.14.4다. 새 패키지는 LangChain 하나다.

```sh
.venv/bin/python -m pytest -q harness/evaluations/test_aft01_contracts.py
.venv/bin/python -m pytest -q harness/evaluations/test_aft01_async.py
.venv/bin/python -m pytest -q harness/evaluations/test_af02.py
./kino check
```

`harness/evaluations/aft01_cases.py`의 `synthetic`을 주입한다. `SyntheticItem`은 AF-02의 메뉴 두 종류와 제한된 요청 문구만 허용하는 합성 전용 계약이다. 등록되지 않은 창은 조회를 시작하지 않는다. 이 경우와 화면 표시 실패는 원문 없이 `unavailable`로 끝난다.

합성 지침과 어휘 대역은 이 PR의 v1, 도구는 각각 버전 1이다. `build(host, synthetic, clock, limits=..., source=...)`로 조립한다. `start`는 현재 창과 권한, 질문 시각, 메모리 스냅숏을 묶고 Task를 돌려준다. 호스트는 같은 이벤트 루프에서 `set`으로 세션 변경을 알리거나 `cancel`로 요청을 취소한다. 세션 등록은 같은 값이라도 새 인증 경계로 보고 이전 세션을 먼저 폐기한다. 새 질문은 요청 검증을 통과한 뒤 기존 질문을 취소한다. 창을 닫거나 로그아웃하면 `close`로 세션도 제거한다. 실제 권한 동기화 경로는 없다.

`start`의 `memo`는 무시한다. 호출자는 Task의 `Outcome.reason`으로 거부·실패·만료를 구별한다. 표시 콜백은 유효한 응답 문구만 받고 목적지인 `window`와 요청 번호 `serial`로 구분한다. 호스트는 두 값을 표시 직전까지 대조한다. 오류 원문과 내부 예외 형식은 외부로 내보내지 않는다. 무효화·만료 뒤에는 실패 안내도 이전 창으로 보내지 않는다.

모델은 매장·행위자·권한 원문과 메모를 받지 않는다. 허용한 도구의 설명·어휘와 선택 힌트를 이용해 호출을 제안한다. 정상 시험의 질문별 기대값은 모델 밖에서만 비교한다. 잘못된 제안과 경합을 만드는 시험은 별도 대역을 주입한다. `create_agent`의 한 그래프 안에서 호출별 근거를 대조하고 화면 문구는 검증한 값으로 만든다. 지침·도구 설명이나 합성 모델의 단어 일치만으로 권한을 허용하지 않는다.

### 합성 시험 결과

구현 전 경로·계약 미구현으로 58건이 실패했다. 추가 시험에서 권한 갱신 실패 뒤 이전 세션 재사용, 자료원 예외 노출, 처리 함수의 종료 사유 위조와 권한 메타데이터 노출을 재현해 수정했다. 리뷰 후 표시 콜백에서 예외 원문과 잘못된 성공 사유가 반환되는 경우, 미등록 창 예외, 하위 폴더에서의 경로 검사 실패를 재현해 수정했다. 재리뷰에서 지적된 두 창의 응답 목적지와 세션 종료 누락도 실패부터 재현했다. 시계가 Future를 주거나 알람 등록에 실패하는 경우, 개별 조회의 조기 시간 초과, 잘못된 질문 시각도 재현해 보완했다. 아래 분모는 pytest 매개변수별 사례다. 같은 사례의 반복 실행은 합산하지 않는다.

| 대상                            |  통과 | 실패 | 미실행 |
| ------------------------------- | ----: | ---: | -----: |
| AFT-01 계약·권한·교체·독립 로딩 | 54/54 |    0 |      0 |
| AFT-01 비동기 경합              | 31/31 |    0 |      0 |
| AF-02 기존 대조군               | 84/84 |    0 |      0 |

`test_synthetic_without_script`의 7건은 한 건씩 실행했다. 정상 4건에서 선택 A41 초안, 최근 확정 A42, 주방 4건·9판·사이드 1개, 선택과 최근 비교를 확인했다. 제안과 실행은 순서대로 각 1·1·1·2회였다. 질문·거부·중단 각 1건은 모두 호출 0회였다. 모델과 도구가 가상 시간을 진행시키지 않는 이 사례의 0ms는 성능 수치로 쓸 수 없다.

- `test_host_processes_c_while_waiting_for_a_and_b_reversed`에서 조회 두 건이 대기하는 동안 호스트가 C를 받았다. 두 번째 조회가 먼저 끝나도 A와 B의 호출별 결과가 유지됐다.
- `test_late_result_is_discarded_without_disturbing_other_window`의 9개 무효화 조건에서 각 2건을 제안하고 1건만 시작했다. 무효화 뒤 추가 실행·늦은 근거의 모델 전달·이전 응답 표시는 모두 0건이다. 다른 창은 매번 완료했다.
- `test_attempt_three_never_runs`의 병렬 후 재시도와 순차 재시도는 각각 3회 제안, 2회 실행이다. 한 번에 3건을 제안하면 묶음 전체를 거절한다. 같은 시점의 서로 다른 독립 조회만 묶는다.
- `test_deadline_spans_provider_model_and_tool`은 가상 100ms 중 수집 40ms, 모델 35ms 뒤 남은 25ms에 도구를 취소했다. 모든 단계가 같은 마감 시각을 쓴다. 시계는 요청마다 독립된 대기 객체를 반환한다. 알람을 등록하고 그래프를 시작하며 모든 대기 객체는 종료 시 회수한다. 도구 자체의 조기 시간 초과는 요청 기한 만료와 구분한다. 시험 종료 시 실행 중인 하위 Task를 검사한다.

## 한계와 복구

호스트와 자료원은 신뢰하는 합성 메모리 구현이다. 동기 스냅숏과 계산이 이벤트 루프를 오래 막거나 하위 작업이 취소에 영구히 응하지 않는 상황에서 강제 회수는 보장하지 않는다. 마감은 새 호출과 결과 전달을 차단한다. 하위 작업 정리를 기다리므로 Task가 마감까지 종료된다는 보장은 없다. 취소를 받고 늦게 종료하는 대역까지 검증했다. 시험용 한도는 운영값으로 확정하지 않는다. 외부 추적을 끄고 합성 시험에서 네트워크 시도를 차단한다. 실모델의 판단 품질·비용, 실제 POS 응답 속도, 업무 쓰기, UIA·MCP·DB 격리와 복구, S0 비교는 평가하지 않았다.

기존 진입점은 새 경로를 호출하지 않는다. 문제가 생기면 `orchestration.bootstrap` 사용을 중단하고 `harness.evaluations.reference.assistant`와 기존 대조군을 사용한다. 의존성까지 되돌릴 때는 AFT-01 변경을 별도 복구 PR로 되돌리고 기준 `0cbbb92`의 `apps/agent-runtime/pyproject.toml`과 `uv.lock`을 함께 대조한다. 잠금 설치 뒤 AF-02와 전체 검사를 다시 실행한다. AF-03은 병합과 회귀 확인 후 별도 요청이 있을 때만 진행한다.
