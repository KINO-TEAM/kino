# AFT-01 · 합성 조회 세 개의 비동기 실행

## 구현 전 배치 대조와 PR 계획

[#113](https://github.com/KINO-TEAM/kino/pull/113) 병합 기준 `0cbbb92`의 [설계](agent-tools.md)와 예약 직후 `fdbe792`의 트리를 대조했다. 기존 `agent_runtime`에는 패키지 진입점과 `assistant.py`, `assistant_reads.py`, `intent.py`, `sold_out.py`만 있다. AF-02의 두 모듈과 `harness/evaluations/test_af02.py`는 그대로 둔다. 기존 진입점에서 새 경로를 불러오지 않는다.

1. `harness/evaluations/test_aft01_contracts.py`와 `test_aft01_async.py`에서 격리·권한·잘못된 계약·교체와 시간·경합 실패를 먼저 확인한다.
2. `context/snapshot.py`는 불변 요청과 HostGuard, `context/provider.py`는 관측 계약을 정의한다. context는 실행기와 비서를 가져오지 않는다. `tools/registry.py`와 `tools/executor.py`는 context에 의존해 세 조회의 등록과 입출력·권한·시도 수를 검사한다.
3. `adapters/screen.py`는 합성 화면과 현재 권한 검사, `adapters/reads.py`는 기존 세 조회 변환을 맡는다. 새 경로에서는 reads만 `assistant_reads`를 가져온다. 어댑터에서 orchestration을 참조하지 않는다.
4. `orchestration/bootstrap.py`에서만 구체 어댑터를 선택한다. `orchestration/runtime.py`는 주입된 계약을 사용해 단일 비동기 그래프와 요청별 취소·기한을 관리한다. 모델에는 허용한 힌트와 검증한 근거만 건넨다. AF-02 독립 로딩과 회귀, 두 매장, 역순 완료와 늦은 결과 폐기를 검증한다.
