"""StoreAccess가 연 트랜잭션 안에서 업무 변경과 감사·Outbox·멱등 기록을 함께 남긴다.

execute_once는 멱등 키를 잠그고 확인한다. execute_change는 키 없이 버전으로 중복을 막는다.
둘 다 기록이 끝나기 전의 COMMIT을 DB가 거부하게 해서 업무 변경만 남는 일을 막는다.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from hmac import compare_digest
from uuid import UUID

from sqlalchemy import Text, cast, func, select, text
from sqlalchemy.orm import Session

from restaurant.shared.clock import Clock
from restaurant.shared.db.unit_of_work import write_handler
from restaurant.shared.db.write_models import (
    AuditEntry,
    IdempotencyRecord,
    OutboxRecord,
    WriteGuard,
)
from restaurant.shared.idempotency import (
    BusinessRejected,
    ChangeRequest,
    ExpiredKey,
    InProgress,
    InputHasher,
    KeyReused,
    Receipt,
    Rejection,
    WriteContract,
    WriteOutcome,
    WriteRequest,
    WriteSuccess,
    canonical,
    checked_body,
    expires_at,
    replayed_body,
    validate_key,
)

records = IdempotencyRecord.__table__
guards = WriteGuard.__table__
_BEFORE_HANDLER = "kino_before_handler"
_ENDED_SAVEPOINT = "handler가 공통 SAVEPOINT를 끝냈거나 자기 SAVEPOINT를 닫지 않았습니다."


@dataclass(frozen=True)
class WriteScope:
    store_id: UUID
    actor_id: UUID
    actor_type: str = "user"

    def identity(self, operation: str, key: str) -> dict:
        return dict(
            store_id=self.store_id,
            actor_type=self.actor_type,
            actor_id=self.actor_id,
            operation=operation,
            idempotency_key=key,
        )


def try_lock(session: Session, scope: WriteScope, operation: str, key: str) -> bool:
    # 충돌해도 잠시 409만 난다. 실제 조회와 UNIQUE는 전체 범위로 한다.
    identity = {k: str(v) for k, v in scope.identity(operation, key).items()}
    digest = sha256(b"kino.write.v1" + canonical(identity)).digest()
    lock_id = int.from_bytes(digest[:8], signed=True)
    return bool(session.scalar(select(func.pg_try_advisory_xact_lock(lock_id))))


@dataclass(frozen=True)
class Binding:
    record_id: UUID | None
    version: int
    digest: bytes


def inspect_key(
    session: Session, scope: WriteScope, request: WriteRequest, hasher: InputHasher, clock: Clock
) -> Receipt | Binding:
    """잠금 획득 뒤 별도 문장으로 최신 커밋을 읽는다. 복구 경로도 반드시 같은 검사."""
    validate_key(request.key)
    if session.connection().get_isolation_level() != "READ COMMITTED":
        raise RuntimeError("멱등 기록 확인에는 READ COMMITTED가 필요합니다.")
    contract = request.contract
    if not try_lock(session, scope, contract.operation, request.key):
        raise InProgress
    identity = scope.identity(contract.operation, request.key)
    row = session.execute(select(records).filter_by(**identity)).mappings().one_or_none()
    if row is None:
        return Binding(None, hasher.active, hasher.digest(request.command))
    if clock() >= row.expires_at:
        raise ExpiredKey
    if not compare_digest(row.input_hash, hasher.digest(request.command, version=row.hash_version)):
        raise KeyReused
    if row.status == "succeeded":
        return Receipt(
            row.result_status,
            replayed_body(contract, row.result_version, row.result_body),
            row.result_version,
            True,
        )
    return Binding(row.id, row.hash_version, row.input_hash)


@contextmanager
def _no_early_commit(session: Session, store_id: UUID, guard_id: UUID) -> Iterator[None]:
    """블록이 끝나기 전에 COMMIT하면 지연 트리거가 실패해 DB가 트랜잭션 전체를 취소한다.

    session.commit()뿐 아니라 같은 연결의 어떤 COMMIT에도 적용된다. 표시 행은 남지 않는다.
    """
    session.execute(guards.insert().values(id=guard_id, store_id=store_id))
    yield
    closed = guards.delete().where(guards.c.id == guard_id).returning(guards.c.id).cte()
    done = select(func.set_config("kino.write_closed", cast(closed.c.id, Text), True))
    if session.scalar(done) is None:
        raise RuntimeError("쓰기 기록을 마무리하지 못했습니다.")


def _run(
    session: Session,
    request: WriteRequest | ChangeRequest,
    handler: Callable[[], WriteSuccess],
    hasher: InputHasher,
    binding: Binding,
) -> WriteSuccess | Rejection:
    """SAVEPOINT 안에서 업무만 실행한다. 업무 거부면 업무 변경만 취소한다.

    바깥 지점은 SQL로 만든다. SQLAlchemy가 모르므로 handler의 Session이나 Connection 객체로 끝낼 수
    없다. 거부는 언제나 여기로 되돌리고, 지점이 없으면 DB 오류로 트랜잭션 전체를 취소한다.
    안쪽 SAVEPOINT를 handler가 끝냈다면 결과를 믿을 수 없어 역시 전체를 취소한다.
    """
    session.execute(text(f"SAVEPOINT {_BEFORE_HANDLER}"))
    try:
        with write_handler(), session.begin_nested() as savepoint:
            connection = session.connection()
            nested = connection.get_nested_transaction()

            def still_open() -> bool:
                # flush가 실패한 session은 SQLAlchemy가 이 SAVEPOINT까지 되돌리고 멈춘 상태다.
                # 그 뒤 Connection으로 쓴 변경은 아래에서 바깥 지점으로 되돌려 없앤다.
                return session.get_nested_transaction() is savepoint and (
                    not savepoint.is_active or connection.get_nested_transaction() is nested
                )

            try:
                outcome = handler()
            except BusinessRejected as error:
                if not still_open():
                    raise RuntimeError(_ENDED_SAVEPOINT) from error
                raise
            if not isinstance(outcome, WriteSuccess):
                raise TypeError(
                    "handler는 WriteSuccess만 반환합니다. 거부는 BusinessRejected입니다."
                )
            if not (still_open() and savepoint.is_active):
                raise RuntimeError(_ENDED_SAVEPOINT)
    except BusinessRejected as error:
        outcome = Rejection(error.code, error.item_ids)
        # 멈춘 session에 더한 객체가 남으면 다음 SQL 직전에 저장을 시도한다.
        session.expunge_all()
        session.execute(text(f"ROLLBACK TO SAVEPOINT {_BEFORE_HANDLER}"))
    # frozen dataclass 안의 중첩 JSON은 여전히 가변이다.
    if not compare_digest(binding.digest, hasher.digest(request.command, version=binding.version)):
        raise ValueError("업무 실행 도중 입력이 바뀌었습니다.")
    return outcome


def _append_evidence(
    session: Session,
    scope: WriteScope,
    request: WriteRequest | ChangeRequest,
    success: WriteSuccess,
    binding: Binding,
    now: datetime,
    make_id: Callable[[], UUID],
) -> None:
    contract = request.contract
    metadata = dict(store_id=scope.store_id, correlation_id=request.correlation_id, occurred_at=now)
    session.execute(
        AuditEntry.__table__.insert().values(
            **metadata,
            id=make_id(),
            actor_type=scope.actor_type,
            actor_id=scope.actor_id,
            operation=contract.operation,
            target_type=success.target_type,
            target_id=success.target_id,
            input_hash=binding.digest,
            hash_version=binding.version,
            approval_id=request.approval_id,
        )
    )
    for event in success.events:
        fields = contract.event_fields.get((event.type, event.schema_version))
        if fields is None:
            raise ValueError("등록하지 않은 이벤트 종류 또는 버전입니다.")
        session.execute(
            OutboxRecord.__table__.insert().values(
                **metadata,
                event_id=make_id(),
                type=event.type,
                schema_version=event.schema_version,
                aggregate_id=event.aggregate_id,
                aggregate_version=event.aggregate_version,
                causation_id=event.causation_id,
                payload=checked_body(event.payload, fields),
            )
        )


def _require_untouched(session: Session) -> None:
    # begin_nested는 기존 변경을 SAVEPOINT 전에 flush한다. 인증 직후 첫 쓰기로 호출한다.
    if session.new or session.dirty or session.deleted:
        raise RuntimeError("업무 변경은 handler 안에서 시작하세요.")


def execute_once(
    session: Session,
    scope: WriteScope,
    request: WriteRequest,
    handler: Callable[[], WriteSuccess],
    *,
    hasher: InputHasher,
    clock: Clock,
    make_id: Callable[[], UUID],
) -> WriteOutcome:
    contract = request.contract
    if not isinstance(contract, WriteContract):
        raise TypeError("멱등 키가 필요한 업무는 WriteContract로 선언하세요.")
    _require_untouched(session)
    binding = inspect_key(session, scope, request, hasher, clock)
    if isinstance(binding, Receipt):
        return binding

    identity = scope.identity(contract.operation, request.key)
    fingerprint = dict(input_hash=binding.digest, hash_version=binding.version)
    with _no_early_commit(session, scope.store_id, make_id()):
        outcome = _run(session, request, handler, hasher, binding)
        now = clock()
        if isinstance(outcome, Rejection):
            if binding.record_id is None:
                session.execute(
                    records.insert().values(
                        **identity,
                        **fingerprint,
                        id=make_id(),
                        status="retryable",
                        created_at=now,
                        expires_at=expires_at(now),
                    )
                )
            return outcome

        body = checked_body(outcome.body, contract.results[contract.result_version])
        result = dict(
            status="succeeded",
            succeeded_at=now,
            expires_at=expires_at(now),
            result_status=outcome.status,
            result_body=body,
            result_version=contract.result_version,
        )
        if binding.record_id is None:
            session.execute(
                records.insert().values(
                    **identity, **fingerprint, **result, id=make_id(), created_at=now
                )
            )
        else:
            update = records.update().filter_by(
                **identity, id=binding.record_id, status="retryable"
            )
            if session.scalar(update.values(**result).returning(records.c.id)) is None:
                raise RuntimeError("멱등 기록의 성공 전환에 실패했습니다.")
        _append_evidence(session, scope, request, outcome, binding, now, make_id)
        return Receipt(outcome.status, body, contract.result_version, False)


def execute_change(
    session: Session,
    scope: WriteScope,
    request: ChangeRequest,
    handler: Callable[[], WriteSuccess],
    *,
    hasher: InputHasher,
    clock: Clock,
    make_id: Callable[[], UUID],
) -> WriteOutcome:
    """키 없는 수정·삭제. 업무 거부면 아무 기록도 남기지 않는다."""
    if not isinstance(request, ChangeRequest):
        raise TypeError("멱등 키가 필요한 업무는 run_write로 실행하세요.")
    request.validate_version()
    contract = request.contract
    _require_untouched(session)
    binding = Binding(None, hasher.active, hasher.digest(request.command))
    with _no_early_commit(session, scope.store_id, make_id()):
        outcome = _run(session, request, handler, hasher, binding)
        if isinstance(outcome, Rejection):
            return outcome
        body = checked_body(outcome.body, contract.result_fields)
        _append_evidence(session, scope, request, outcome, binding, clock(), make_id)
        return Receipt(outcome.status, body, None, False)
