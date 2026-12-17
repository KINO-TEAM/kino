"""shared 쓰기 원장. 쓰기는 Core INSERT로 하고 감사와 Outbox를 다시 읽지 않는다."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from restaurant.shared.db.base import Base, UuidPk, kst_of


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "store_id",
            "actor_type",
            "actor_id",
            "operation",
            "idempotency_key",
            name="uq_idempotency_scope_key",
        ),
        CheckConstraint(
            "length(idempotency_key) > 0 AND length(input_hash) = 32 AND hash_version > 0",
            name="input",
        ),
        CheckConstraint(
            "(status = 'retryable' AND succeeded_at IS NULL AND result_status IS NULL "
            "AND result_body IS NULL AND result_version IS NULL) OR "
            "(status = 'succeeded' AND succeeded_at IS NOT NULL AND result_status IS NOT NULL "
            "AND result_status BETWEEN 200 AND 299 AND result_version IS NOT NULL "
            "AND result_version > 0 AND result_body IS NOT NULL "
            "AND jsonb_typeof(result_body) = 'object')",
            name="outcome",
        ),
        Index("ix_idempotency_expiry", "store_id", "expires_at", "id"),
        {"schema": "shared"},
    )
    id: Mapped[UuidPk]
    store_id: Mapped[UUID]
    actor_type: Mapped[str]
    actor_id: Mapped[UUID]
    operation: Mapped[str]
    idempotency_key: Mapped[str] = mapped_column(String(64))
    input_hash: Mapped[bytes]
    hash_version: Mapped[int]
    status: Mapped[str]
    result_status: Mapped[int | None]
    result_body: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    result_version: Mapped[int | None]
    created_at: Mapped[datetime]
    created_at_kst: Mapped[datetime] = kst_of("created_at")
    succeeded_at: Mapped[datetime | None]
    succeeded_at_kst: Mapped[datetime | None] = kst_of("succeeded_at")
    expires_at: Mapped[datetime]
    expires_at_kst: Mapped[datetime] = kst_of("expires_at")


class AuditEntry(Base):
    __tablename__ = "audit_entries"
    __table_args__ = ({"schema": "shared", "implicit_returning": False},)
    id: Mapped[UuidPk]
    store_id: Mapped[UUID]
    actor_type: Mapped[str]
    actor_id: Mapped[UUID]
    operation: Mapped[str]
    target_type: Mapped[str]
    target_id: Mapped[UUID]
    input_hash: Mapped[bytes]
    hash_version: Mapped[int]
    approval_id: Mapped[UUID | None]
    correlation_id: Mapped[UUID]
    occurred_at: Mapped[datetime]
    occurred_at_kst: Mapped[datetime] = kst_of("occurred_at")


class OutboxRecord(Base):
    __tablename__ = "outbox_events"
    __table_args__ = (
        CheckConstraint("schema_version > 0 AND aggregate_version > 0", name="versions"),
        {"schema": "shared", "implicit_returning": False},
    )
    event_id: Mapped[UuidPk]
    store_id: Mapped[UUID]
    type: Mapped[str]
    schema_version: Mapped[int]
    aggregate_id: Mapped[UUID]
    aggregate_version: Mapped[int]
    correlation_id: Mapped[UUID]
    causation_id: Mapped[UUID | None]
    occurred_at: Mapped[datetime]
    occurred_at_kst: Mapped[datetime] = kst_of("occurred_at")
    payload: Mapped[dict] = mapped_column(JSONB)


class WriteGuard(Base):
    """공통 쓰기가 도는 동안만 있는 표시. 커밋된 행은 없다(migration의 지연 트리거 참고)."""

    __tablename__ = "write_guards"
    __table_args__ = ({"schema": "shared", "prefixes": ["UNLOGGED"]},)
    id: Mapped[UuidPk]
    store_id: Mapped[UUID]
