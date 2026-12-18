---
name: kino-db-migration
description: Alembic 리비전을 새로 만들거나 검토할 때 모델 등록, 스키마 차이, 복구와 매장 격리를 검증한다.
---

공통 DB 규칙은 [database-change](../database-change/SKILL.md), 명령과 권한 예시는 [공통 기반 사용법](../../../packages/business-core/README.md)을 따른다. 저장소 루트의 로컬 개발 DB만 대상으로 한다.

1. 기존 head를 `.venv/bin/alembic heads`로 확인한다. 최신 main의 다른 migration과 겹치면 순서를 검토하고 임의로 merge 리비전을 만들지 않는다.
2. 모델 변경 전에 `./kino db migrate`로 로컬 DB를 기존 head에 맞춘다. 대상 모델을 `migrations/env.py`에 등록한다. 구현 요청이면 `.venv/bin/alembic revision --autogenerate -m "create_menu_items"`의 예시 이름을 작업에 맞게 바꿔 실행한다.
3. 생성된 SQL의 DROP, 이름 변경, 기존 행의 NOT NULL 전환과 잠금 영향을 직접 검토한다. 스키마·권한·RLS 정책 누락, 다른 매장을 참조하는 외래 키를 살핀다. 검증용 가짜 매장 두 곳을 쓴다.
4. `./kino db test`로 단일 head, 반영 전후 차이와 복구를 확인한다. [매장 간 검증](../tenant-isolation-check/SKILL.md)을 함께 실행한다. DB를 초기화해야 한다면 대상과 데이터 손실을 명시하고 별도 동의가 있는 경우에만 진행한다.
5. 리비전과 부모 ID, 영향받는 데이터, 되돌리는 방법, 성공한 검사와 미확인 범위를 PR에 기록한다.
