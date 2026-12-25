# ADR-026 · Windows 실기 대기와 두 담당자의 병렬 개발

Status: accepted, 2026-12-25 KST. 현석이 실기 대기와 일상 개발을 분리하고 두 담당자가 병렬로 작업할 수 있도록 요청했다. 담당자별 실제 착수와 운영 권한은 별도다.

## Context

[ADR-025](ADR-025-windows-practice.md)의 BASE-09가 [#125](https://github.com/KINO-TEAM/kino/pull/125)로 병합됐다. [#127](https://github.com/KINO-TEAM/kino/pull/127)은 macOS에서 합성 주문으로 다섯 창을 시험한 DESK-01 초안이다. 원격 브랜치의 존재만으로 한 사람의 모든 신규 예약이 막혔다. 성근의 첫 평가도 현석의 매장 규칙 작성까지 기다렸다.

## Decision

- **Windows 검증**은 DESK-01에 남긴다. [작업표](../../tasks/backlog.json)의 `hold`와 `verification_head`가 있는 DESK-01은, 검토한 원격 브랜치 끝 커밋과 정확히 일치할 때 개발 중인 카드 수에서 뺀다. [검토한 커밋](https://github.com/KINO-TEAM/kino/commit/a9eab5ff2192753c2857c421048d530608cce8a8)은 보류 상태다. 번호, 브랜치, 커밋, 초안 상태는 예약 직전 GitHub에서도 대조한다. 예약 예외는 현석의 DESK-01과 아래에 명시한 SIX-01 두 건에 한정한다.
- **병합 조건**은 그대로다. 실기 대기 중에는 DESK-01 완료 기록, 재예약, DESK-03 및 RELEASE-01 착수가 불가능하다. RELEASE-01에 DESK-01을 직접 추가했다. DESK-04의 성능·복구 조건도 Electron 배포 전에 확인한다. Windows와 무관한 계약·비서·웹·합성 시험은 별도 PR로 진행한다.
- **독립 작업**은 담당자별 최신 milestone 결과를 따른다. 현석의 SIX-01과 성근의 EVAL-00은 독립적이다. 같은 단계·우선순위 안에서만 `rank`가 낮은 순으로 고른다. 미지정은 100이다. QA-01의 P0는 유지한다. EVAL-01에서 기존 AF-03 결과 채점을 EVAL-00으로 분리한다. EVAL-01은 EVAL-00과 WORLD-01 양쪽의 완료 기록이 필요하다.
- **담당 수락**은 [ADR-024](ADR-024-mvp-six.md)대로 본인이 결정한다. 성근의 EVAL-00과 기존에 수락만 남은 합성·로컬 작업 일곱 건은 `accept_on_claim`으로 표시한다. 본인의 명시적인 요청 범위에서만 `claim --accept-assignment 성근`로 한 건씩 예약하며 카드 담당자명과 대조해 옵션 사용 사실을 남긴다. 플래그는 신원 확인 기능이 아니다. 제삼자가 대신 수락하거나 기존 동의를 추정하지 않는다. 다른 승인 조건이 있는 카드는 원래 보류를 유지한다.
- **공통 계약**은 현석이 작성하고 성근이 같은 합성 입력을 읽어 검토한다. 계약 변경과 소비자 변경을 독립 PR로 분리한다. [ORCA 인계](../context/HANDOFF.md)의 소유 경계와 재개 순서를 따른다.

## SIX-01 계약 확정과 인계

2026-12-25 현석이 [#129의 Python 모델](https://github.com/KINO-TEAM/kino/blob/a2f9f3878d49798c3e1e6e0566f91f51f4ffa583/packages/contracts/src/kino_contracts/six.py)과 [합성 사례 6건](https://github.com/KINO-TEAM/kino/blob/a2f9f3878d49798c3e1e6e0566f91f51f4ffa583/fixtures/mvp/six.json)을 여섯 업무의 참조 계약 v1으로 확정했다. 성근에게 [확정·공유 기록](https://github.com/KINO-TEAM/kino/pull/129#issuecomment-8061136189)을 전달했다. 기존 공동 검토 요청을 철회했고 회신은 재개·병합 조건에 포함하지 않는다. 다른 카드의 담당 수락, DB 변경 교차 검토와 실기 승인은 유지한다.

계획 PR #137에서 SIX-01의 hold와 verification_head를 함께 해제한다. 그 전까지 원격 작업표는 이전 대기 상태를 표시한다. #137 병합 뒤 기존 #129는 현석의 진행 건으로 돌아간다. 신규 예약 없이 그 브랜치에 최신 main을 반영하고 이전 공동 검토 문구를 바로잡는다. 계약 입력이 바뀌면 차이와 호환성을 다시 검증한다. 검사를 마친 뒤 완료 기록, 독립 코드 리뷰, CI 및 병합 지시를 확인한다.

계약 결정과 구현 완료는 별개다. #129가 병합되기 전까지 TOSS-01 등 의존 카드는 기존 선행 조건을 유지한다. DEMO-01은 SIX-01 코드에 의존하지 않지만 한 사람 한 건 규칙에 따라 #129를 마친 뒤 작업표에서 다음 후보를 조회한다. Windows 실기 대기 예외는 DESK-01에 유지한다.

## Alternatives and consequences

초안 브랜치를 삭제하거나 모든 초안을 무시하면 복구와 중복 작업 방지가 어려워진다. 실기 시험 전에 완료로 기록하면 후속 작업의 근거가 사라진다. 검토한 커밋 하나로 범위를 좁혀 변경 시 기존 진행 작업 차단이 다시 적용되게 했다. 원격 브랜치가 사라져도 해당 카드는 자동 재예약하지 않고 `--after DESK-01`은 `missing`을 반환한다.

## Evidence and recovery

[기존 완료 기록](../../tasks/completed/BASE-09.json) · [실기 판정표](../architecture/desk-01-readiness.md) · [예약 회귀 검사](../../tests/test_tasks.py)

1. 실기 자원과 담당이 준비되면 현석의 다른 작업을 먼저 인계한다. 별도 계획 PR로 DESK-01의 `verification_head`와 실기 보류를 함께 해제한다. 기존 브랜치를 지우거나 새로 예약하지 않는다.
2. 최신 main을 기존 #127에 반영하고 검증할 소스 SHA를 다시 고정한다. WSL2 검증본, 전용 Windows 11 x64 VM 패키지와 서명, 별도 비영업 시험기의 창·입력·복구·통신 증거를 대조한다. 앱 코드가 바뀌면 해당 시험을 다시 한다.
3. 필수 증거를 갖춘 뒤에만 같은 PR에 완료 기록을 추가하고 최신 리뷰·CI·병합 지시를 확인한다. 실기 재보류는 검토한 새 SHA와 사유를 계획 PR에 기록한다. 분리 로직에 문제가 있으면 신규 예약을 중단하고 기존 브랜치를 보존한 채 계획과 선택기 변경을 함께 되돌린다.
