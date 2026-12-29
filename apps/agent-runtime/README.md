# KINO 비서 · OpenClaw

[ADR-038](../../docs/decisions/ADR-038-openclaw.md)에 따라 `orchestration.bootstrap.build`의 기본 실행기는 OpenClaw다. 저장소 소스에서 별도로 실행하는 합성 매장용이다. POS에서 주문을 처리하는 데 Node 비서나 모델은 필요하지 않다.

## 실행

저장소 루트에서 `./kino bootstrap`을 마치고 지원되는 Node 24(24.16 이상)를 사용한다. SDK는 별도 잠금 파일로 설치한다. 설치 후 평가에는 모델 키나 Gateway 설정이 필요 없다.

```sh
npm ci --prefix apps/agent-runtime/openclaw --ignore-scripts --no-audit --no-fund
npm --prefix apps/agent-runtime/openclaw run doctor
.venv/bin/python -m harness.evaluations.openclaw
.venv/bin/python -m pytest -q harness/evaluations/openclaw_integration.py
KINO_AFT01_OPENCLAW=1 .venv/bin/python -m pytest -q -W error::pytest.PytestUnraisableExceptionWarning harness/evaluations/test_aft01_async.py harness/evaluations/test_aft01_contracts.py
.venv/bin/python -m harness.evaluations.af03 --summary
```

`doctor`는 Node와 SDK 버전, Agent Core 로딩과 DB 모듈 차단을 검사한다. `KINO_AFT01_OPENCLAW=1`은 기존 AFT-01 계약과 비동기 시험을 실제 SDK로 반복하는 평가 전용 설정이다. 첫 번째 평가는 합성 사례마다 OpenClaw SDK와 AFT-01을 별도로 실행한다. 실제 모델 대신 동일한 고정 어휘 대역을 사용한다. 주문 번호만 주어졌을 때 영업일을 묻는 경우 외에 응답·도구 호출·제안 수·중단 이유·가상 시계가 달라지면 실패한다. 후속 검사는 역순으로 끝나는 병렬 호출, 혼잡 신호와 알림 억제를 다룬다. 마지막 명령은 기존 세 경로의 결과를 재현한다. 가상 시계는 Node 기동을 포함한 체감 시간이 아니다.

## 실행 경계

1. Python 호스트가 질문 시점의 창·매장·사용자와 선택 주문 버전을 고정한다. `memo`는 버린다. 요청 전용 표준 입출력으로 합성 질문, 고정 지침과 허용 도구 스키마를 전달한다.
2. OpenClaw SDK의 `Agent`가 모델 턴을 요청하면 호스트가 조회 후보 전체를 검증하고 ID를 발급한다. `get_order`, `get_latest_order`, `get_kitchen_load` 외의 도구 및 등록되지 않은 버전은 거절한다. SDK의 실제 도구 호출은 기존 `ToolExecutor`로 돌아간다. SDK에 DB 자격 증명이나 매장 선택권이 없다.
3. 호스트는 호출 ID와 반환된 근거를 대조하고 정해진 문장만 표시한다. 세션 변경·호출 초과·시간 만료·SDK 부재 시 다른 모델에 재전송하지 않는다. 요청의 시한과 별도로 가상 시계 정지에 대비한 15초 제한이 있다.
4. `KitchenWatch`는 사용자 세션별로 생성한다. 중복 억제 범위는 이 객체 하나다. 호스트가 실행 중인 asyncio 이벤트 루프에서 혼잡 상태 변경 시 `poll()`을 호출한다. `current()`가 반환하는 신호는 Core가 제안할 수 있다고 판단한 경우에만 만들며, 거절·단절 시 `None`으로 바꾼다. 기본 꺼짐이며 직접 입력보다 우선하지 않는다. [연결 예시](../../harness/evaluations/openclaw_integration.py)는 합성 주방과 Core의 혼잡 계산을 사용한다.

운영 데이터나 외부 모델은 사용하지 않는다. Node에는 빈 환경과 실행 폴더 읽기 권한을 주며 별도 네트워크 격리를 보장하지 않는다. Gateway·장기 기억·화면 제어를 활성화하지 않는다. 실험을 멈추려면 호스트에서 감시와 비서 호출을 끈다. 실행기 변경의 복구는 이 PR을 되돌린다.

## 기존 오프라인 의도 평가

[ADR-016](../../docs/decisions/ADR-016-local-validation.md)의 가짜 매장만 대상으로 한다. 저장소 루트에서 `./kino check`를 실행하면 [I01~I14](../../docs/architecture/agent-intent.md)를 [평가 코드](../../harness/evaluations/test_intent.py)에서 재현한다. 의존성을 설치한 뒤에는 `.venv/bin/python -m pytest harness/evaluations -q`로 이 평가만 실행할 수 있다.

- 10종의 고정 예시 문구만 가짜 모델로 보낸다. 다른 문구는 수동 확인으로 돌린다. 실제 모델의 한국어 인식 정확도나 지침 길이에 따른 성능은 측정하지 않는다.
- POS에서 사용할 수 있는 정보를 본뜬 합성 세션을 사용한다. 매장, 행위자, 접근 가능 여부, 선택 대상과 화면 세대를 조회 전후에 대조한다. 실제 인증이나 POS 전송은 연결하지 않았다.
- 신규 주문서는 초안, 접수 주문은 조회용 견적, 대상 불명은 선택 질문으로 구분한다. 가격은 읽기 전용 대역이 반환한다. 품절 승인을 입력해도 변경을 실행하지 않는다. I12는 이미 저장된 결과를 다시 읽는 경우만 다룬다. 승인 후 변경과 중복 재개는 AI-02에서 별도로 검증한다.
- 의도 평가 그래프는 요청마다 새로 만들고 체크포인트를 저장하지 않는다. LangGraph 의존성인 LangSmith의 추적을 명시적으로 끄기 위해 해당 모듈을 직접 참조한다. 평가 테스트는 Python 소켓의 connect·connect_ex·sendto 및 주요 이름 조회 함수를 차단한다. 프로세스 전체의 네트워크 격리는 별도다. 운영 데이터, 자격 증명, 외부 모델이나 매장 메모를 입력하지 않는다.

실험을 제거하려면 워크스페이스의 평가 패키지, 테스트 경로와 잠금 파일 변경을 함께 되돌린다. 기존 POS나 API에는 평가 실행 경로가 없다.

## AI-02 품절 확인 예행

[로컬 도구 계약](../../docs/contracts/local-assistant-tools.md)에 따라 테스트 호스트가 가짜 사장과 메뉴 한 건의 확인 요청을 만든다. [예행 검사](../core-api/tests/test_sold_out_experiment.py)는 모의 REST와 모의 도구를 같은 메모리 저장소에 연결한다. 사장이 확인하는 화면은 테스트 함수로 대신한다. 기본 앱에는 등록하지 않는다.

- `SoldOutRehearsal.start()`는 결과를 조회한 뒤 확인 대기 중인 작업 한 건을 중단한다. 그래프 상태에는 작업 참조와 진행 코드만 넣는다. 실행에 필요한 세션과 권한은 테스트 호스트가 관리한다.
- `resume()`은 확인 결과를 조회한다. 거절되거나 만료되면 변경하지 않는다. 대상·버전·판매 상태가 바뀌면 `CONFLICT`로 멈춘다. 새 확인은 호스트가 새 작업으로 요청해야 한다. 권한이 사라져도 작업을 멈춘다. 승인된 경우에만 별도 노드에서 실행을 요청한다.
- 성공은 `APPLIED`와 호스트가 알려 준 미리보기 버전보다 정확히 1 큰 정수 버전을 확인한다. 승인 상태를 읽지 못하면 새 작업으로 확인해야 한다. 응답 유실 후에는 결과부터 조회한다. `MANUAL`이면 품절 상태를 직접 확인할 때까지 재실행하지 않는다. 그래프 시작 전에 승인된 경우에는 `READY`만 보고한다. 대기 기록 없이 재개하면 미반영 작업은 수동 확인으로 돌린다. 메모리 체크포인트가 없어도 호스트에 기존 작업 참조와 기록이 남아 있으면 결과를 대조할 수 있다. 호스트 재시작 후 영속 복구는 검증하지 않았다.

저장소 루트에서 `./kino check`로 모의 동작을 검사한다. `./kino db test`는 모의 그래프를 대기시켜 놓고 독립된 기존 Core REST로 합성 포장 주문을 접수한다. 그래프와 Core가 연결된 환경의 동시 실행은 미검증이다. 실제 POS 화면이나 결제, 운영 품절 처리와 연결하지 않는다. 실험을 끝내면 테스트 객체와 대기 중인 메모리 작업을 함께 폐기한다.
