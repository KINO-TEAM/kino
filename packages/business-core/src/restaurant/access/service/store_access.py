"""매장 업무의 입구. 소속과 권한을 확인한 트랜잭션만 업무 코드에 넘긴다."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import time
from uuid import UUID

from sqlalchemy.orm import Session

from restaurant.access.domain.errors import StoreNotFoundError
from restaurant.access.domain.permissions import Permission, Role, require_permission
from restaurant.access.domain.ports import AuthenticatedUser
from restaurant.access.repository import context
from restaurant.shared.db import UnitOfWork


@dataclass(frozen=True, slots=True)
class StoreContext:
    """확인이 끝난 매장 문맥. session과 함께 블록 안에서만 쓴다."""

    session: Session
    store_id: UUID
    user: AuthenticatedUser
    role: Role
    business_day_cutoff: time
    """Asia/Seoul 기준 HH:MM. UTC나 서버 시간대로 읽지 않는다."""


class StoreAccess:
    """Application Service가 UnitOfWork 대신 받아 매장 트랜잭션을 연다.

    소속은 토큰이 아니라 DB에서 매번 확인하므로 해제·역할 변경이 다음 요청부터 적용된다.
    이미 시작한 트랜잭션은 끝까지 처리된다.
    """

    def __init__(self, unit_of_work: UnitOfWork) -> None:
        self._unit_of_work = unit_of_work

    @contextmanager
    def open(
        self, user: AuthenticatedUser, store_id: UUID, permission: Permission
    ) -> Iterator[StoreContext]:
        with self._unit_of_work() as session:
            context.enter_user(session, user.id)
            role = context.role_in_store(session, user.id, store_id)
            if role is None:
                raise StoreNotFoundError
            require_permission(role, permission)
            context.enter_store(session, store_id)
            cutoff = context.business_day_cutoff(session, store_id)
            yield StoreContext(session, store_id, user, role, cutoff)
