# 작업별 인계 기록

`./kino tasks record`가 현재 카드의 `ID.json`을 만든다. 중단 시에는 이 파일을 만들지 않고 초안 PR로 인계한다. 필수 값은 `status`(done), `id`, `owner`, `tool`(codex 또는 claude), `result`(변경 결과), `checks`(성공·실패 사례와 실제 검사 결과), `remaining`(한계와 재개 조건)이다. 같은 파일을 자동 덮어쓰지 않는다. 변경 후 직접 정정하고 다시 검사한다.

구현 PR과 함께 병합된 기록만 완료로 센다. 기존 병합 내역은 [기준선](../../docs/project-status.md)에 남긴다. PR 링크와 최종 SHA는 Git 이력에서 확인한다. `git log -1 -- tasks/completed/ID.json`으로 병합 커밋을 찾을 수 있다. 기록을 지워야 하는 회귀는 관련 후속 작업의 의존성과 증거를 함께 검토한다.
