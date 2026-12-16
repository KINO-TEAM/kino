# Kino agent entry point

Kino는 자체 POS GUI를 검증한 뒤 기존 POS를 대체하는 Restaurant OS 프로젝트다.
현재 단계는 **개발 하네스**다. 제품 기능 구현은 별도 작업으로 요청받았을 때만 시작한다.

## Read progressively

1. [지식 지도](docs/index.md)에서 작업에 필요한 정본만 선택한다.
2. 제품 범위 변경은 [제품 기획](docs/product.md), 설계 변경은 [아키텍처](docs/architecture/overview.md)를 먼저 읽는다.
3. [미결정 정책](docs/decisions/open-questions.md)을 임의로 확정하지 않는다.
4. 계약·DB·모듈·MCP·화면·결정 기록·검증·테스트·디버깅·매장 격리·멱등성·Adapter 작업에는 [공유 Skills](harness/skills/README.md)를 사용한다.

## Non-negotiable boundaries

- 핵심 거래는 LLM 없이 동작한다. Agent Runtime에 운영 DB 자격 증명을 주지 않는다.
- REST와 MCP는 같은 Application Service를 호출한다.
- 모듈은 자기 데이터만 수정한다. 다른 모듈은 공개 계약으로 접근한다.
- 매장 권한, 멱등성, 트랜잭션, 감사 기록을 업무 실행 경계에서 보장한다.
- 비밀값·실매장 개인정보를 Git/평가 fixture에 넣지 않는다.
- 기존 파일 보존. 추측한 정책, 가짜 검증 결과, 제품용 빈 폴더를 만들지 않는다.

## Work and verify

- 시작: `./kino doctor`; 최초 환경 설치: `./kino bootstrap`.
- Windows는 WSL2 Ubuntu의 Linux 홈에서만 실행한다(`/mnt/c`·Git Bash 금지). 텍스트 파일은 LF.
- 변경 후: `./kino check`. 포맷 수정: `./kino format`.
- 계획·변경·실제 검사·남은 제한을 PR에 기록한다.
- 코드와 관련 계약/정본 문서는 같은 PR에서 갱신한다.
- 검사 통과는 하네스 검증이다. 제품·DB 격리·장애 복구 검증으로 표현하지 않는다.
- 하위 AGENTS.md는 지역 규칙만 추가한다. 이 문서를 복제하지 않는다.
