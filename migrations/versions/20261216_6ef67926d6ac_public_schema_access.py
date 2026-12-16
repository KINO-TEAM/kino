"""public 스키마 접근을 앱 계정의 사용 권한만으로 제한한다.

Revision ID: 6ef67926d6ac
Revises:
Create Date: 2026-12-16

업무 테이블은 없다. 계정 자체는 비밀번호가 필요해 scripts/db_roles.sql이 만든다.
"""

from alembic import op

revision = "6ef67926d6ac"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA public TO kino_app")


def downgrade() -> None:
    op.execute("REVOKE USAGE ON SCHEMA public FROM kino_app")
    op.execute("GRANT USAGE ON SCHEMA public TO PUBLIC")  # PostgreSQL 17 기본값
