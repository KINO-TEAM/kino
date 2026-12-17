"""access 스키마의 테이블. 앱 계정은 stores·memberships를 읽기만 한다."""

from __future__ import annotations

from datetime import datetime, time
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Time, text
from sqlalchemy.orm import Mapped, mapped_column

from restaurant.shared.db import Base, UuidPk, kst_of

SCHEMA = "access"


class Store(Base):
    __tablename__ = "stores"
    __table_args__ = (
        CheckConstraint(
            "extract(second FROM business_day_cutoff) = 0 AND business_day_cutoff < '24:00'",
            name="business_day_cutoff_minute",
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[UuidPk]
    name: Mapped[str]
    business_day_cutoff: Mapped[time] = mapped_column(
        Time(),
        server_default=text("'05:00'"),
        comment="영업일 마감 시각(Asia/Seoul HH:MM). 이 시각 전의 주문은 전날 영업일이다.",
    )
    created_at: Mapped[datetime]
    created_at_kst: Mapped[datetime] = kst_of("created_at")


class User(Base):
    __tablename__ = "users"
    __table_args__ = ({"schema": SCHEMA},)

    id: Mapped[UuidPk]
    display_name: Mapped[str]
    created_at: Mapped[datetime]
    created_at_kst: Mapped[datetime] = kst_of("created_at")


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'staff')", name="role"),
        {"schema": SCHEMA},
    )

    store_id: Mapped[UUID] = mapped_column(ForeignKey(Store.id), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey(User.id), primary_key=True)
    role: Mapped[str]
    created_at: Mapped[datetime]
    created_at_kst: Mapped[datetime] = kst_of("created_at")
