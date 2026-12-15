# Kino Basic Harness Implementation Plan

**Goal:** 제품 코드 없이 두 개발자가 공유할 개발 환경과 검증 가능한 지식 구조를 구축한다.
**Architecture:** 저장소 문서가 정본이며 AGENTS.md가 탐색 진입점이다. 프로젝트 내부 도구 설치와 같은 로컬/CI 검증 명령을 사용한다.
**Tech Stack:** Python 3.12, Node 24, uv, pnpm, Ruff, pytest, Prettier, GitHub Actions.
**Spec:** 사용자 승인된 기본 하네스 설계 및 [제품 범위](../../product.md).
**Execution:** 사용자가 구축을 승인했으므로 현재 세션에서 직접 실행한다. 제품 구현 및 원격 배포는 제외한다.

## Global constraints

- 기존 파일 보존. 대상 폴더는 사전 확인 결과 비어 있음.
- 실제 결제/리뷰 자동화/권한 없는 배달 연동은 제외.
- 미결정 정책을 구현 또는 확정하지 않음.
- 제품용 빈 디렉터리, 가짜 제품 테스트, 비밀값 생성 금지.

## Review focus

- 잘못된 작업 경로: 루트 자동 탐지 및 공백 경로 테스트.
- 상대 import 우회: AST 기반 의존 검사 테스트.
- 고장난 전역 pnpm: 프로젝트 내부 pnpm을 정상 Node로 실행.
- 문서 링크·규칙 드리프트: 링크 및 필수 경로 검사.
- 제품 코드 부재: 검증 결과에 미구현 범위 명시.

## Tasks

- [x] 1. AGENTS.md, docs/, shared skills: 제품 범위·설계·미결정 사항·협업 절차 작성. 문서 링크 검사로 확인.
- [x] 2. pyproject.toml, package.json, toolchain 설정, scripts/dev.py: bootstrap/doctor/check 명령과 lockfile 생성. 동결 설치 재실행으로 검증.
- [x] 3. harness/check.py, tests/test_harness.py: 금지 import·깨진 링크를 실패시키는 검사와 정상/위반 fixture 테스트 구현. pytest로 검증.
- [x] 4. .github/workflows/verify.yml, PR 양식: 로컬과 동일한 check 실행. 원격 실행/보호 규칙은 미설정으로 명시.
- [x] 5. 전체 검사·환경 진단·민감 파일 제외 확인 후 완료 기록. 제품/DB/브라우저 검증은 미실행으로 보고.
