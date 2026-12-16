"""모든 모듈의 ORM 모델이 함께 쓰는 Base와 칸 타입(ADR-005)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from sqlalchemy import BigInteger, Computed, DateTime, Dialect, MetaData
from sqlalchemy.orm import DeclarativeBase, MappedColumn, mapped_column
from sqlalchemy.types import TypeDecorator

from restaurant.shared.clock import to_utc
from restaurant.shared.ids import new_id
from restaurant.shared.money import Money


class UtcDateTime(TypeDecorator[datetime]):
    """timestamptz. 시간대 없는 시각은 저장 전에 거부하고, 읽을 때는 UTC로 돌려준다."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else to_utc(value)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else to_utc(value)


class MoneyWon(TypeDecorator[Money]):
    """정수 원 bigint. PostgreSQL이 실수를 말없이 반올림하므로 Money만 받는다."""

    impl = BigInteger
    cache_ok = True

    def process_bind_param(self, value: Money | None, dialect: Dialect) -> int | None:
        if value is None:
            return None
        if not isinstance(value, Money):
            raise TypeError("금액 칸에는 Money만 저장해요.")
        return value.amount

    def process_result_value(self, value: Any, dialect: Dialect) -> Money | None:
        # sum(bigint)은 Decimal로 돌아온다.
        return None if value is None else Money.won(int(value))


UuidPk = Annotated[UUID, mapped_column(primary_key=True, default=new_id)]


def kst_of(utc_column: str) -> MappedColumn[Any]:
    """같은 테이블의 UTC 칸을 한국 시간으로 보여 주는 생성 칸. 앱은 쓰지 않고 읽기만 한다."""
    return mapped_column(
        DateTime(timezone=False),
        Computed(f"{utc_column} AT TIME ZONE 'Asia/Seoul'", persisted=True),
    )


class Base(DeclarativeBase):
    # UPDATE 뒤에도 *_kst 같은 DB 계산값을 바로 받아 온다. 없으면 커밋 뒤 읽을 때 실패한다.
    # 모델이 자기 설정을 더할 때는 {**Base.__mapper_args__, ...}로 합친다.
    __mapper_args__: dict[str, Any] = {"eager_defaults": True}

    # 제약 이름이 고정돼야 Alembic이 나중에 이름으로 바꾸거나 지울 수 있다.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: UtcDateTime(), Money: MoneyWon()}
