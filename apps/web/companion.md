# 피자 KINO 점주·주방 합성 연습

저장소 루트에서 `./kino bootstrap` 후 아래 명령으로 실행한다.

```sh
cd apps/web
./node_modules/.bin/vite --host 127.0.0.1 --port 5167 --strictPort
```

같은 Chrome 프로필의 [점주](http://127.0.0.1:5167/companion.html?practice=owner)와 [주방](http://127.0.0.1:5167/companion.html?practice=kitchen)을 함께 연다. 서로 다른 기기·프로필·포트는 공유하지 않는다. 개발 전용 companion.html과 src/companions/entry.ts에서만 시작한다. 일반 빌드에는 진입점을 추가하지 않는다.

1. 점주가 #43을 열고 주방에서 조리 시작을 누른다. 점주 상세에 조리 중이 나타나면 취소할 수 없다. 주방에서 완료 후 처리 이력에서 확인한다. 완료·취소 전표는 다시 열어 조회만 한다.
2. 점주가 대기 중인 #47 상세에서 품절 또는 중복 접수를 고른 뒤 번호와 사유를 확인한다. 취소하면 주방 처리 이력으로 이동한다. 조리 시작과 경합하면 먼저 저장된 변경만 남는다.
3. 예약은 주문과 독립된 합성 일정이다. 초기화 직후와 1분 후에 앱 안에서 알린다. 읽음 처리, 지금부터 1분·10분 뒤로 변경, 예약 취소를 시험한다. 닫힌 동안 도래한 알림은 다음 조회에 표시한다.
4. 재동기화로 저장본을 다시 읽는다. 읽을 수 없는 경우 브라우저 저장 권한을 확인한다. 연습 초기화는 두 화면의 기록을 지운다.

## 연결 경계

Screen은 src/companions/store.ts의 PracticePort를 받는다. read()는 전체 State를 조회하고 subscribe(refresh)는 재조회 신호를 구독한 뒤 해제 함수를 반환한다. commit(expected, command)는 같은 세대(epoch)와 버전(rev)에서만 Action 또는 reset을 적용하고 새 State를 반환한다. null은 손상 복구용이다. Web Locks로 직렬화하고 IndexedDB의 kino.companions.practice.v1에서 한 트랜잭션으로 읽고 쓴다. BroadcastChannel은 재조회만 알린다. 브라우저 저장소를 직접 편집하는 사용자에 대한 보안 경계는 없다.

fixtures/mvp/shift.json의 7건과 마지막 주방 상태를 사용한다. 예약은 operations.json의 phone·courier 사례를 별도 일정으로 재구성했다. #43 여덟 조각은 추가 합성 예시다. 주문 채널·수령 방식은 생성된 Order 타입을 따른다. 합성 참조 키와 정해진 문구만 사용한다. 고객 원문, 실제 PIN, 운영 연결, 환불, 외부 취소·푸시, 재고·폐기 처리는 없다. 실제 POS 연결에는 별도 승인된 서비스 계약과 매장 권한·점주 인증·감사·멱등성 검증이 필요하다. KDS-03·04, RES-01, PUSH-01 완료 근거로 쓰지 않는다.

## 검사

개발 서버를 켠 채 저장소 루트에서 실행한다. 마지막 인자는 합성 화면 캡처 전용 폴더다.

```sh
.tools/uv/bin/uv run --locked --isolated --only-group pos-e2e python apps/web/companion_smoke.py ../companion-evidence
./kino check
```

Chrome 터치 에뮬레이션으로 가로·세로 배치, 주문과 예약, 오래된 화면, 저장 실패, 복구를 확인한다. 실기기·실매장 검증은 별도다.
