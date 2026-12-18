"""core-worker용 매장별 정리 한 배치. 호출자가 제한된 정리 권한과 트랜잭션을 제공한다."""

from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from restaurant.shared.clock import Clock, utc_now
from restaurant.shared.db.writes import WriteScope, records, try_lock

# RLS가 적용되는 역할에 맞는 policy가 없으면 DB는 오류 없이 0행을 준다.
_HIDDEN_BY_RLS = text(
    """
    SELECT row_security_active('shared.idempotency_records') AND EXISTS (
        SELECT FROM (VALUES ('r'), ('w'), ('d')) AS needed (command)
        WHERE NOT EXISTS (
            SELECT FROM pg_policy p
            WHERE p.polrelid = 'shared.idempotency_records'::regclass AND p.polpermissive
              AND p.polcmd IN (needed.command::"char", '*')
              AND EXISTS (SELECT FROM unnest(p.polroles) AS r
                          WHERE CASE WHEN r = 0 THEN true ELSE pg_has_role(r, 'USAGE') END)))
    """
)


def prune_expired(
    session: Session, store_id: UUID, *, clock: Clock = utc_now, limit: int = 1000
) -> int:
    if not 1 <= limit <= 1000:
        raise ValueError("배치 크기는 1~1000이어야 합니다.")
    if session.scalar(_HIDDEN_BY_RLS):
        raise RuntimeError("정리 역할에 멱등 기록의 RLS policy가 없어 아무것도 지울 수 없습니다.")
    c = records.c
    expired = (c.store_id == store_id) & (c.expires_at <= clock())
    candidates = (
        select(c.id, c.actor_id, c.actor_type, c.operation, c.idempotency_key)
        .where(expired)
        .order_by(c.expires_at, c.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    # 실행 중인 키는 기다리지 않는다. 업무 트랜잭션도 이 잠금을 커밋까지 보유한다.
    ids = [
        row.id
        for row in session.execute(candidates)
        if try_lock(
            session,
            WriteScope(store_id, row.actor_id, row.actor_type),
            row.operation,
            row.idempotency_key,
        )
    ]
    if not ids:
        return 0
    return session.execute(records.delete().where(expired, c.id.in_(ids))).rowcount
