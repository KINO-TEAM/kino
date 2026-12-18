"""매장 쓰기 입구. COMMIT 결과가 불명확하면 새 매장 문맥에서 확인만 한다."""

import logging
from collections.abc import Callable
from uuid import UUID

from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from restaurant.access.domain.permissions import Permission
from restaurant.access.domain.ports import AuthenticatedUser
from restaurant.access.service.store_access import StoreAccess, StoreContext
from restaurant.shared.clock import Clock, utc_now
from restaurant.shared.db.writes import WriteScope, execute_change, execute_once, inspect_key
from restaurant.shared.idempotency import (
    ChangeRequest,
    ChangeUnconfirmed,
    InProgress,
    InputHasher,
    Receipt,
    Rejection,
    WriteOutcome,
    WriteRequest,
    WriteRolledBack,
    WriteSuccess,
)
from restaurant.shared.ids import new_id

_CONNECTION_ERRORS = (DBAPIError, PoolTimeout, OSError)
_log = logging.getLogger(__name__)


def _scope(ctx: StoreContext) -> WriteScope:
    return WriteScope(ctx.store_id, ctx.user.id)


def _log_unconfirmed(step: str, request: WriteRequest | ChangeRequest, error: Exception) -> None:
    """원인을 찾을 단서만 남긴다. DB 오류 문장에는 입력값이 섞일 수 있어 적지 않는다."""
    _log.warning(
        "%s: operation=%s correlation_id=%s error=%s sqlstate=%s",
        step,
        request.contract.operation,
        request.correlation_id,
        type(error).__name__,
        getattr(getattr(error, "orig", None), "sqlstate", None),
    )


def run_write(
    access: StoreAccess,
    user: AuthenticatedUser,
    store_id: UUID,
    permission: Permission,
    request: WriteRequest,
    handler: Callable[[StoreContext], WriteSuccess],
    *,
    hasher: InputHasher,
    clock: Clock = utc_now,
    make_id: Callable[[], UUID] = new_id,
) -> WriteOutcome:
    """멱등 키가 필요한 업무를 한 번만 실행한다. 업무 거부는 커밋 뒤 Rejection으로 돌려준다."""
    outcome = None
    try:
        with access.open(user, store_id, permission) as ctx:
            outcome = execute_once(
                ctx.session,
                _scope(ctx),
                request,
                lambda: handler(ctx),
                hasher=hasher,
                clock=clock,
                make_id=make_id,
            )
        return outcome
    except IntegrityError:
        # COMMIT 때의 제약 위반은 DB가 확실히 취소했고 재시도해도 같다. 원인을 그대로 알린다.
        raise
    except _CONNECTION_ERRORS as error:
        if outcome is None:
            # 아직 COMMIT에 도달하지 않았다. 검증/업무/기록 실패를 숨기지 않는다.
            raise
        lost = error

    # 정상 반환을 준비하고 블록을 나가던 중 연결이 끊겼다. 기존 Session은 쓰지 않는다.
    _log_unconfirmed("commit unconfirmed", request, lost)
    try:
        with access.open(user, store_id, permission) as ctx:
            state = inspect_key(ctx.session, _scope(ctx), request, hasher, clock)
    except (InProgress, *_CONNECTION_ERRORS) as error:
        # 이전 트랜잭션이 아직 잠금을 쥐고 있거나 DB에 다시 닿지 못했다.
        _log_unconfirmed("commit recheck failed", request, error)
        raise InProgress from lost
    if isinstance(state, Receipt):
        return state
    if isinstance(outcome, Rejection) and state.record_id is not None:
        return outcome
    # 같은 primary에서 이전 트랜잭션 잠금이 풀린 뒤 읽은 최신 상태에 성공이 없다.
    # 이 호출에서 handler를 재실행하지 않고, 다음 요청이 다시 잠금과 검증을 거친다.
    raise WriteRolledBack from lost


def run_change(
    access: StoreAccess,
    user: AuthenticatedUser,
    store_id: UUID,
    permission: Permission,
    request: ChangeRequest,
    handler: Callable[[StoreContext, int | None], WriteSuccess],
    *,
    hasher: InputHasher,
    clock: Clock = utc_now,
    make_id: Callable[[], UUID] = new_id,
) -> WriteOutcome:
    """멱등 키 없는 수정·삭제를 감사·Outbox와 함께 저장한다.

    handler는 받은 버전을 UPDATE·DELETE 조건에 넣고, 바뀐 행이 없으면 BusinessRejected로
    거부한다. 응답을 저장하지 않으므로 커밋 결과를 모르면 재실행하지 않고 ChangeUnconfirmed다.
    """
    outcome = None
    try:
        with access.open(user, store_id, permission) as ctx:
            outcome = execute_change(
                ctx.session,
                _scope(ctx),
                request,
                lambda: handler(ctx, request.expected_version),
                hasher=hasher,
                clock=clock,
                make_id=make_id,
            )
        return outcome
    except IntegrityError:
        raise
    except _CONNECTION_ERRORS as error:
        if outcome is None:
            raise
        _log_unconfirmed("commit unconfirmed", request, error)
        if isinstance(outcome, Rejection):
            return outcome  # 저장할 것이 없었으므로 커밋 결과와 관계없이 거부다.
        raise ChangeUnconfirmed from error
