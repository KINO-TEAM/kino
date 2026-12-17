"""현재 트랜잭션의 사용자·매장 문맥. RLS policy가 이 값을 읽는다."""

from __future__ import annotations

from datetime import time
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from restaurant.access.domain.permissions import Role
from restaurant.access.repository.models import Membership, Store


def _set_local(session: Session, name: str, value: UUID) -> None:
    # 세 번째 인자 true: 트랜잭션이 끝나면 사라져 연결 풀의 다음 요청에 남지 않는다.
    session.execute(select(func.set_config(name, str(value), True)))


def enter_user(session: Session, user_id: UUID) -> None:
    _set_local(session, "kino.user_id", user_id)


def enter_store(session: Session, store_id: UUID) -> None:
    _set_local(session, "kino.store_id", store_id)


def role_in_store(session: Session, user_id: UUID, store_id: UUID) -> Role | None:
    role = session.scalar(
        select(Membership.role).where(
            Membership.user_id == user_id, Membership.store_id == store_id
        )
    )
    return None if role is None else Role(role)


def business_day_cutoff(session: Session, store_id: UUID) -> time:
    return session.scalars(select(Store.business_day_cutoff).where(Store.id == store_id)).one()
