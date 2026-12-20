"""실제 StoreAccess와 앱 역할로 쓰기 경계를 검사한다. 업무 테이블만 테스트 전용이다."""

import logging
import socket
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from alembic import command
from restaurant.access import public
from restaurant.shared import idempotency as writes
from restaurant.shared.db import Base, UnitOfWork, create_db_engine, create_session_factory
from restaurant.shared.db.cleanup import prune_expired
from restaurant.shared.db.writes import WriteScope, try_lock
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

pytestmark = pytest.mark.integration
NOW = datetime(2026, 1, 1, tzinfo=UTC)
TABLES = ("idempotency_records", "audit_entries", "outbox_events")


def in_other_thread(call):
    """다른 요청처럼 실행한다. handler 안의 금지 표시는 스레드를 넘어가지 않는다."""
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(call).result()


def test_new_tables_have_policies_even_without_app_grants(migrator_engine):
    with migrator_engine.connect() as conn:
        names = set(
            conn.scalars(
                text(
                    "SELECT tablename FROM pg_policies WHERE schemaname='shared' "
                    "AND policyname='store_isolation'"
                )
            )
        )
        assert set(TABLES) <= names


@pytest.fixture(scope="module")
def probe(migrator_engine):
    with migrator_engine.begin() as conn:
        for sql in (
            "CREATE TABLE public.write_probe(store_id uuid NOT NULL, id uuid PRIMARY KEY,"
            " version integer NOT NULL DEFAULT 1)",
            "GRANT INSERT, SELECT, UPDATE, DELETE ON public.write_probe TO kino_app",
            "ALTER TABLE public.write_probe ENABLE ROW LEVEL SECURITY",
            "CREATE POLICY store_isolation ON public.write_probe "
            "USING (store_id = (SELECT public.current_store_id())) "
            "WITH CHECK (store_id = (SELECT public.current_store_id()))",
        ):
            conn.execute(text(sql))
    yield
    with migrator_engine.begin() as conn:
        conn.execute(text("DROP TABLE public.write_probe"))


@pytest.fixture
def world(probe, migrator_engine):
    stores, users = [uuid4(), uuid4()], [uuid4(), uuid4()]
    with migrator_engine.begin() as conn:
        for table, column, ids in (("stores", "name", stores), ("users", "display_name", users)):
            conn.execute(
                text(
                    f"INSERT INTO access.{table}(id,{column},created_at) VALUES (:id,'test',now())"
                ),
                [{"id": i} for i in ids],
            )
        conn.execute(
            text("INSERT INTO access.memberships VALUES (:s,:u,'owner',now(),DEFAULT)"),
            [{"s": s, "u": u} for s in stores for u in users],
        )
    yield stores, users
    with migrator_engine.begin() as conn:
        for table in ("public.write_probe", *(f"shared.{t}" for t in TABLES), "access.memberships"):
            conn.execute(text(f"DELETE FROM {table} WHERE store_id = ANY(:ids)"), {"ids": stores})
        for table, ids in (("stores", stores), ("users", users)):
            conn.execute(text(f"DELETE FROM access.{table} WHERE id = ANY(:ids)"), {"ids": ids})


@pytest.fixture
def unit_of_work(migrated_database):
    """여러 연결을 동시에 쓰는 테스트가 다른 테스트의 연결 풀을 바꾸지 않게 한다."""
    engine = create_db_engine(migrated_database.url)
    try:
        yield UnitOfWork(create_session_factory(engine))
        assert engine.pool.checkedout() == 0
    finally:
        engine.dispose()


@pytest.fixture
def case(world, unit_of_work):

    stores, users = world
    contract = writes.WriteContract(
        "probe.create", {1: frozenset({"id"})}, {("probe.created", 1): frozenset({"id"})}
    )
    request = writes.WriteRequest(contract, "K", {"n": 1, "memo": "synthetic-only"}, uuid4())
    access = public.StoreAccess(unit_of_work)
    hasher = writes.InputHasher(1, {1: bytes(range(32))})

    def handler(ctx):
        target = uuid4()
        ctx.session.execute(
            text("INSERT INTO public.write_probe VALUES (:s,:id)"),
            {"s": ctx.store_id, "id": target},
        )
        body = {"id": str(target)}
        return writes.WriteSuccess(
            201,
            body,
            "probe",
            target,
            events=(writes.OutboxEvent("probe.created", 1, target, 1, body),),
        )

    def run(
        *,
        req=request,
        action=handler,
        user=users[0],
        store=stores[0],
        now=NOW,
        source=access,
        signer=hasher,
    ):
        return public.run_write(
            source,
            public.AuthenticatedUser(user),
            store,
            public.Permission.MENU_WRITE,
            req,
            action,
            hasher=signer,
            clock=lambda: now,
        )

    return request, handler, run


def rows(engine, world, table):
    with engine.connect() as conn:
        return (
            conn.execute(
                text(f"SELECT * FROM {table} WHERE store_id = ANY(:ids)"), {"ids": world[0]}
            )
            .mappings()
            .all()
        )


def counts(engine, world):
    return [
        len(rows(engine, world, t))
        for t in ("public.write_probe", *(f"shared.{n}" for n in TABLES))
    ]


def test_lost_response_replays_original_after_key_rotation(case, world, migrator_engine):
    req, _, run = case
    original = run()
    replay = run(
        req=replace(req, correlation_id=uuid4()),
        now=NOW + timedelta(days=1),
        signer=writes.InputHasher(2, {1: bytes(range(32)), 2: bytes(range(1, 33))}),
    )
    assert original.status == replay.status == 201
    assert original.body == replay.body
    assert not original.replayed and replay.replayed
    assert counts(migrator_engine, world) == [1, 1, 1, 1]
    for table in TABLES:
        (record,) = rows(migrator_engine, world, "shared." + table)
        assert "synthetic-only" not in str(record)
        if table != "idempotency_records":
            assert record.correlation_id == req.correlation_id
        else:
            assert record.expires_at == writes.expires_at(NOW)
    with pytest.raises(writes.KeyReused):
        run(req=replace(req, command={"n": 2}))


def test_savepoint_failure_binds_input_without_saving_error(case, world, migrator_engine):
    req, handler, run = case

    def reject(ctx):
        handler(ctx)
        raise writes.BusinessRejected("SOLD_OUT")

    for days in (0, 2):
        assert run(action=reject, now=NOW + timedelta(days=days)).code == "SOLD_OUT"
        assert counts(migrator_engine, world) == [0, 1, 0, 0]
        (record,) = rows(migrator_engine, world, "shared.idempotency_records")
        assert record.status == "retryable" and record.result_body is None
        assert record.expires_at == writes.expires_at(NOW)
    with pytest.raises(writes.KeyReused):
        run(req=replace(req, command={"n": 2}))
    success = NOW + timedelta(days=3)
    assert not run(now=success).replayed
    assert run(now=success).replayed
    assert counts(migrator_engine, world) == [1, 1, 1, 1]
    (result,) = rows(migrator_engine, world, "shared.idempotency_records")
    assert result.input_hash == record.input_hash
    assert result.expires_at == writes.expires_at(success)


def test_nested_independent_connections_cannot_run_the_same_key(case, world, migrator_engine):
    req, handler, run = case

    def while_locked(ctx):
        for other in (req, replace(req, command={"n": 2})):
            with pytest.raises(writes.InProgress):
                in_other_thread(lambda req=other: run(req=req))
        return handler(ctx)

    assert not run(action=while_locked).replayed
    assert counts(migrator_engine, world) == [1, 1, 1, 1]


def test_independent_scopes_and_permission_revocation(case, world, migrator_engine):
    req, _, run = case
    stores, users = world
    run()
    run(store=stores[1])
    run(user=users[1])
    run(req=replace(req, contract=replace(req.contract, operation="probe.other")))
    assert counts(migrator_engine, world) == [4, 4, 4, 4]
    with migrator_engine.begin() as conn:
        conn.execute(
            text("UPDATE access.memberships SET role='staff' WHERE store_id=:s"), {"s": stores[0]}
        )
    with pytest.raises(public.PermissionDeniedError):
        run()


@pytest.mark.parametrize("failure", ["business", "audit_entries", "outbox_events"])
def test_system_failure_rolls_back_everything(case, world, migrator_engine, failure):
    _, handler, run = case

    def broken(ctx):
        result = handler(ctx)
        if failure == "business":
            raise TimeoutError
        return result

    if failure != "business":
        with migrator_engine.begin() as conn:
            conn.execute(
                text(
                    f"ALTER TABLE shared.{failure} ADD CONSTRAINT probe_fail "
                    f"CHECK (store_id <> '{world[0][0]}')"
                )
            )
    try:
        with pytest.raises(TimeoutError if failure == "business" else DBAPIError):
            run(action=broken)
    finally:
        if failure != "business":
            with migrator_engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE shared.{failure} DROP CONSTRAINT probe_fail"))
    assert counts(migrator_engine, world) == [0, 0, 0, 0]
    assert not run().replayed


@pytest.mark.parametrize("destination", ["body", "event", "unknown"])
def test_undeclared_payload_rolls_back(case, world, migrator_engine, destination):
    _, handler, run = case

    def unsafe(ctx):
        success = handler(ctx)
        bad = {"contact": {"phone": "synthetic-only"}}
        if destination == "body":
            return replace(success, body=bad)
        evt = success.events[0]
        return replace(
            success,
            events=(
                replace(evt, payload=bad) if destination == "event" else replace(evt, type="other"),
            ),
        )

    with pytest.raises(ValueError):
        run(action=unsafe)
    assert counts(migrator_engine, world) == [0, 0, 0, 0]


@pytest.mark.parametrize("mode", ["committed", "rolled_back", "unknown"])
def test_commit_confirmation_lost_never_blindly_reexecutes(
    case, world, unit_of_work, migrator_engine, mode
):
    _, handler, run = case
    access = public.StoreAccess(unit_of_work)
    attempts = 0

    class Interrupted:
        @contextmanager
        def open(self, *args):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                with access.open(*args) as ctx:
                    yield ctx
                    if mode != "committed":
                        raise TimeoutError
                raise TimeoutError
            if mode == "unknown":
                raise TimeoutError
            with access.open(*args) as ctx:
                yield ctx

    if mode == "committed":
        assert run(source=Interrupted()).replayed
    else:
        with pytest.raises(writes.InProgress if mode == "unknown" else writes.WriteRolledBack):
            run(source=Interrupted())
        assert counts(migrator_engine, world) == [0, 0, 0, 0]
        assert not run().replayed
    assert attempts == 2
    assert counts(migrator_engine, world) == [1, 1, 1, 1]


def test_exact_expiry_and_store_scoped_cleanup(case, world, migrator_engine):

    req, _, run = case
    stores, _ = world
    expiry = writes.expires_at(NOW)
    run()
    run(store=stores[1])
    run(req=replace(req, key="second"))
    run(req=replace(req, key="active"), now=NOW + timedelta(days=1))
    assert run(now=expiry - timedelta(microseconds=1)).replayed
    with pytest.raises(writes.ExpiredKey):
        run(now=expiry)
    with Session(migrator_engine) as session, session.begin():
        with pytest.raises(ValueError):
            prune_expired(session, stores[0], clock=lambda: expiry, limit=0)
        assert prune_expired(session, stores[0], clock=lambda: expiry, limit=1) == 1
    with Session(migrator_engine) as session, session.begin():
        assert prune_expired(session, stores[0], clock=lambda: expiry) == 1
        assert prune_expired(session, stores[0], clock=lambda: expiry) == 0
    assert counts(migrator_engine, world) == [4, 2, 4, 4]
    assert run(req=replace(req, key="active"), now=expiry).replayed
    with pytest.raises(writes.ExpiredKey):
        run(store=stores[1], now=expiry)


def test_cleanup_skips_key_in_use_and_rechecks_extended_expiration(case, world, migrator_engine):

    _, handler, run = case

    def reject(ctx):
        raise writes.BusinessRejected("SOLD_OUT")

    run(action=reject)
    expiry = writes.expires_at(NOW)

    def near_boundary(ctx):
        with Session(migrator_engine) as session, session.begin():
            assert prune_expired(session, world[0][0], clock=lambda: expiry) == 0
        return handler(ctx)

    run(action=near_boundary, now=expiry - timedelta(seconds=1))
    with Session(migrator_engine) as session, session.begin():
        assert prune_expired(session, world[0][0], clock=lambda: expiry) == 0
    assert run(now=expiry).replayed


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE shared.audit_entries SET target_type='tamper'",
        "DELETE FROM shared.audit_entries",
        "UPDATE shared.idempotency_records SET input_hash = input_hash",
        "DELETE FROM shared.idempotency_records",
        "DELETE FROM shared.outbox_events",
        "SELECT * FROM shared.outbox_events",
        "SELECT * FROM shared.audit_entries",
    ],
)
def test_api_cannot_read_internal_logs_or_rewrite_evidence(case, world, unit_of_work, sql):
    _, _, run = case
    run()
    with (
        pytest.raises(DBAPIError) as error,
        public.StoreAccess(unit_of_work).open(
            public.AuthenticatedUser(world[1][0]), world[0][0], public.Permission.MENU_WRITE
        ) as ctx,
    ):
        ctx.session.execute(text(sql))
    assert error.value.orig.sqlstate == "42501"


def test_rls_protects_same_store_other_actor_and_success_is_final(case, world, unit_of_work):
    _, _, run = case
    stores, users = world
    for store in stores:
        run(store=store)
    run(user=users[1])
    with public.StoreAccess(unit_of_work).open(
        public.AuthenticatedUser(users[0]), stores[0], public.Permission.MENU_WRITE
    ) as ctx:
        pid = ctx.session.scalar(text("SELECT pg_backend_pid()"))
        visible = ctx.session.execute(
            text("SELECT store_id,actor_id FROM shared.idempotency_records")
        )
        assert visible.all() == [(stores[0], users[0])]
        assert (
            ctx.session.execute(
                text("UPDATE shared.idempotency_records SET result_body='{}'")
            ).rowcount
            == 0
        )
    with unit_of_work() as session:
        assert session.scalar(text("SELECT pg_backend_pid()")) == pid
        assert session.scalar(text("SELECT count(*) FROM shared.idempotency_records")) == 0
        assert session.scalar(text("SELECT public.current_store_id()")) is None
        assert session.scalar(text("SELECT public.current_user_id()")) is None
        assert (
            session.scalar(
                text(
                    "SELECT count(*) FROM pg_locks "
                    "WHERE locktype='advisory' AND pid=pg_backend_pid()"
                )
            )
            == 0
        )


@pytest.mark.parametrize("table", TABLES)
def test_direct_cross_store_insert_denied(case, world, unit_of_work, migrator_engine, table):
    _, _, run = case
    run()
    (original,) = rows(migrator_engine, world, "shared." + table)

    target = Base.metadata.tables["shared." + table]
    data = {key: value for key, value in original.items() if not key.endswith("_kst")}
    data["store_id"] = world[0][1]
    data["event_id" if table == "outbox_events" else "id"] = uuid4()
    with (
        pytest.raises(DBAPIError) as error,
        public.StoreAccess(unit_of_work).open(
            public.AuthenticatedUser(world[1][0]), world[0][0], public.Permission.MENU_WRITE
        ) as ctx,
    ):
        ctx.session.execute(target.insert().values(**data))
    assert error.value.orig.sqlstate == "42501"


def test_nonempty_downgrade_keeps_all_evidence(case, world, migrator_engine, alembic_config):

    _, _, run = case
    run()
    with pytest.raises(RuntimeError, match="refusing destructive downgrade"):
        command.downgrade(alembic_config, "a3c5e1f70b24")
    assert counts(migrator_engine, world) == [1, 1, 1, 1]


def test_rollback_on_retry_does_not_erase_original_binding(case, world, migrator_engine):
    req, handler, run = case

    def reject(ctx):
        raise writes.BusinessRejected("SOLD_OUT")

    def broken(ctx):
        handler(ctx)
        raise RuntimeError("probe")

    run(action=reject)
    with pytest.raises(RuntimeError, match="probe"):
        run(action=broken)
    with pytest.raises(writes.KeyReused):
        run(req=replace(req, command={"n": 3}))
    assert counts(migrator_engine, world) == [0, 1, 0, 0]


def test_after_commit_retry_cannot_bypass_revocation(case, world, migrator_engine, unit_of_work):
    _, _, run = case
    access = public.StoreAccess(unit_of_work)

    class Revoked:
        @contextmanager
        def open(self, *args):
            with access.open(*args) as ctx:
                yield ctx
            with migrator_engine.begin() as conn:
                conn.execute(
                    text("DELETE FROM access.memberships WHERE store_id=:store"),
                    {"store": world[0][0]},
                )
            raise TimeoutError

    with pytest.raises(public.StoreNotFoundError):
        run(source=Revoked())
    assert counts(migrator_engine, world) == [1, 1, 1, 1]


def test_competing_request_still_in_flight_during_recovery(
    case, world, unit_of_work, migrator_engine
):
    _, handler, run = case

    access = public.StoreAccess(unit_of_work)
    attempts = 0

    class Lost:
        @contextmanager
        def open(self, *args):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                with access.open(*args) as ctx:
                    yield ctx
                    raise TimeoutError
            with access.open(*args) as competitor, access.open(*args) as ctx:
                assert try_lock(
                    competitor.session, WriteScope(ctx.store_id, ctx.user.id), "probe.create", "K"
                )
                yield ctx

    with pytest.raises(writes.InProgress):
        run(source=Lost())
    assert counts(migrator_engine, world) == [0, 0, 0, 0]


def test_retry_uses_original_validated_input(case, world, migrator_engine):
    req, handler, run = case

    def mutate(ctx):
        req.command["n"] = 2
        return handler(ctx)

    with pytest.raises(ValueError):
        run(action=mutate)
    assert counts(migrator_engine, world) == [0, 0, 0, 0]


# --- 실제 연결 장애 ---------------------------------------------------------------------------


class CommitCutter:
    """첫 COMMIT을 본 순간 앱 쪽 연결을 끊는 TCP 중계기.

    deliver=True면 COMMIT을 서버에 전달하고 응답만 잃는다. False면 COMMIT이 도착하지 않고
    서버 쪽 연결은 열린 채 남는다. 네트워크가 끊긴 것을 서버가 모르는 상황이다.
    """

    def __init__(self, url, *, deliver):
        self.target, self.deliver, self.server_side = (url.host, url.port), deliver, None
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.url = url.set(host="127.0.0.1", port=self.listener.getsockname()[1])
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                app, _ = self.listener.accept()
            except OSError:
                return
            server = socket.create_connection(self.target)
            for source, sink in ((app, server), (server, app)):
                threading.Thread(target=self._pump, args=(source, sink, app), daemon=True).start()

    def _pump(self, source, sink, app):
        try:
            while data := source.recv(65536):
                if source is app and self.server_side is None and b"COMMIT" in data:
                    self.server_side = sink
                    app.shutdown(socket.SHUT_RDWR)
                    if self.deliver:
                        sink.sendall(data)
                    return
                sink.sendall(data)
            if sink is not self.server_side:
                sink.close()
        except OSError:
            pass

    def close(self):
        self.listener.close()
        if self.server_side is not None:
            with suppress(OSError):  # 다른 스레드가 읽는 중이라 close만으로는 끊기지 않는다.
                self.server_side.shutdown(socket.SHUT_RDWR)
            self.server_side.close()


@pytest.fixture
def cut_commit(migrated_database):
    opened = []

    def start(*, deliver, **options):
        cutter = CommitCutter(migrated_database.url, deliver=deliver)
        engine = create_db_engine(cutter.url, **options)
        opened.append((cutter, engine))
        return public.StoreAccess(UnitOfWork(create_session_factory(engine)))

    yield start
    for cutter, engine in opened:
        cutter.close()
        engine.dispose()


def test_parallel_requests_with_one_key_execute_once(case, world, migrator_engine):
    req, _, run = case

    def attempt(request, gate):
        gate.wait()
        try:
            return "replayed" if run(req=request).replayed else "executed"
        except writes.InProgress:
            return "busy"

    for n in range(10):
        request, gate = replace(req, key=f"parallel-{n}"), threading.Barrier(5)
        with ThreadPoolExecutor(5) as pool:
            seen = Counter(pool.map(lambda _, r=request, g=gate: attempt(r, g), range(5)))
        assert seen["executed"] == 1
    assert counts(migrator_engine, world) == [10, 10, 10, 10]


@pytest.fixture
def transaction_end(case, migrator_engine):
    """업무 트랜잭션에 묶인 잠금이 풀릴 때까지 다른 연결에서 기다린다.

    커밋·롤백·유휴 종료 중 하나가 일어나야 잠금이 풀린다. 대기 상한 초과는 검사 실패다.
    """
    _, handler, _ = case
    key = uuid4().int & ((1 << 63) - 1)
    lock = text("SELECT pg_advisory_xact_lock(:key)")
    started = False

    def marked(ctx, *_):
        nonlocal started
        ctx.session.execute(lock, {"key": key})
        started = True
        return handler(ctx)

    def wait():
        assert started, "handler never entered the transaction"
        try:
            with migrator_engine.begin() as observer:
                observer.execute(text("SET LOCAL lock_timeout='4s'"))
                observer.execute(lock, {"key": key})
        except DBAPIError as error:
            # 관찰 연결의 실패가 앱 연결의 유휴 종료로 오인되면 안 된다.
            raise AssertionError("업무 트랜잭션 종료를 확인하지 못했습니다.") from error

    return marked, wait


def test_commit_delivered_but_acknowledgement_lost(
    case, world, migrator_engine, cut_commit, transaction_end
):
    _, _, run = case
    marked, wait = transaction_end
    try:
        assert run(source=cut_commit(deliver=True), action=marked).replayed
    except writes.InProgress:
        pass  # 서버가 아직 COMMIT을 처리하는 중이면 확인을 미룬다.
    wait()
    assert run().replayed
    assert counts(migrator_engine, world) == [1, 1, 1, 1]


def test_abandoned_transaction_releases_key_after_idle_timeout(
    case, world, migrator_engine, cut_commit, transaction_end, caplog
):
    """시간 제한이 없으면 서버가 끊김을 모르는 동안 같은 키가 계속 진행 중으로 남는다."""
    req, _, run = case
    marked, wait = transaction_end

    # 진행 중 잠금은 test_nested_independent_connections_cannot_run_the_same_key에서
    # 두 연결을 동기화해 확인한다. 여기서 재요청하면 유휴 종료와 경합한다.
    source = cut_commit(deliver=False, idle_in_transaction_seconds=1)
    with caplog.at_level(logging.WARNING), pytest.raises(writes.InProgress) as error:
        run(source=source, action=marked)
    assert isinstance(error.value.__cause__, DBAPIError)
    assert str(req.correlation_id) in caplog.text and "synthetic-only" not in caplog.text
    wait()
    assert counts(migrator_engine, world) == [0, 0, 0, 0]
    assert not run().replayed


def test_idle_timeout_ends_stalled_handler_but_not_running_sql(
    case, world, migrator_engine, migrated_database, transaction_end
):
    _, handler, run = case
    engine = create_db_engine(migrated_database.url, idle_in_transaction_seconds=1)
    source = public.StoreAccess(UnitOfWork(create_session_factory(engine)))

    marked, wait = transaction_end

    def stalled(ctx):
        result = marked(ctx)
        wait()
        return result

    def slow_sql(ctx):
        ctx.session.execute(text("SELECT pg_sleep(1.5)"))
        return handler(ctx)

    try:
        with pytest.raises(DBAPIError):
            run(source=source, action=stalled)
        assert counts(migrator_engine, world) == [0, 0, 0, 0]
        assert not run(source=source, action=slow_sql).replayed
    finally:
        engine.dispose()


def test_connections_have_bounded_idle_and_dead_peer_detection(app_engine):
    with app_engine.connect() as conn:
        assert conn.scalar(text("SHOW idle_in_transaction_session_timeout")) == "30s"
        fd = conn.connection.driver_connection.fileno()
        with socket.socket(fileno=socket.dup(fd)) as sock:
            # macOS exposes idle time as TCP_KEEPALIVE and returns a nonzero flag
            # for SO_KEEPALIVE. TCP_USER_TIMEOUT is Linux-only (ADR-010).
            mac = sys.platform == "darwin"
            idle = socket.TCP_KEEPALIVE if mac else socket.TCP_KEEPIDLE
            enabled = sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE)
            assert enabled != 0 if mac else enabled == 1
            assert sock.getsockopt(socket.IPPROTO_TCP, idle) == 10
            assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL) == 5
            assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT) == 3
            if not mac:
                assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT) == 25_000


def test_constraint_failure_at_commit_keeps_its_cause(case, world, migrator_engine):
    _, handler, run = case
    with migrator_engine.begin() as conn:
        conn.execute(text("CREATE TABLE public.parent_probe(id uuid PRIMARY KEY)"))
        conn.execute(
            text(
                "CREATE TABLE public.child_probe(id uuid REFERENCES public.parent_probe "
                "DEFERRABLE INITIALLY DEFERRED)"
            )
        )
        conn.execute(text("GRANT INSERT ON public.child_probe TO kino_app"))

    def orphan(ctx):
        ctx.session.execute(text("INSERT INTO public.child_probe VALUES (gen_random_uuid())"))
        return handler(ctx)

    try:
        with pytest.raises(IntegrityError):
            run(action=orphan)
    finally:
        with migrator_engine.begin() as conn:
            conn.execute(text("DROP TABLE public.child_probe, public.parent_probe"))
    assert counts(migrator_engine, world) == [0, 0, 0, 0]


# --- handler가 트랜잭션 경계를 벗어나지 못하는지 -----------------------------------------------


def raw_driver_commit(ctx):
    ctx.session.connection().connection.driver_connection.commit()


EARLY_COMMITS = {
    "session": lambda ctx: ctx.session.commit(),
    "connection": lambda ctx: ctx.session.connection().commit(),
    "driver": raw_driver_commit,
    "sql": lambda ctx: ctx.session.execute(text("COMMIT")),
    "sql_end": lambda ctx: ctx.session.execute(text("/* x */ END")),
    "sql_chain": lambda ctx: ctx.session.execute(text("COMMIT AND CHAIN")),
    "other_store": lambda ctx: ctx.session.execute(
        text("SELECT set_config('kino.store_id', '', true); COMMIT")
    ),
}


@pytest.mark.filterwarnings("ignore:nested transaction already deassociated")
@pytest.mark.parametrize("swallow", [False, True])
@pytest.mark.parametrize("how", EARLY_COMMITS)
@pytest.mark.parametrize("keyed", [True, False])
def test_handler_cannot_commit_before_evidence(
    case, change, world, migrator_engine, how, swallow, keyed
):
    """커밋한 뒤 알아채는 것이 아니라 COMMIT 자체가 실패해 업무 변경도 남지 않아야 한다."""
    _, handler, run = case

    def early(ctx, *_):
        result = handler(ctx)
        try:
            EARLY_COMMITS[how](ctx)
        except Exception:
            if not swallow:
                raise
        return result

    with pytest.raises(Exception) as error:  # noqa: PT011 - 경로마다 예외 종류가 다르다.
        run(action=early) if keyed else change(action=early)
    if not swallow:  # SAVEPOINT 정리 오류가 뒤따를 수 있어 원인 사슬에서 찾는다.
        chain, cause = [], error.value
        while cause is not None:
            chain.append(getattr(getattr(cause, "orig", cause), "sqlstate", None))
            cause = cause.__context__
        assert "2D000" in chain
    assert counts(migrator_engine, world) == [0, 0, 0, 0]
    assert not run().replayed
    assert counts(migrator_engine, world) == [1, 1, 1, 1]


def test_handler_cannot_open_a_second_transaction(case, world, unit_of_work, migrator_engine):
    _, handler, run = case

    def separate(ctx):
        with public.StoreAccess(unit_of_work).open(
            ctx.user, ctx.store_id, public.Permission.MENU_WRITE
        ) as other:
            return handler(other)

    with pytest.raises(RuntimeError, match="새 트랜잭션"):
        run(action=separate)
    assert counts(migrator_engine, world) == [0, 0, 0, 0]
    assert not run().replayed  # 금지 표시는 handler가 끝나면 풀린다.


def test_nested_savepoints_still_work_and_guard_leaves_no_rows(case, world, migrator_engine):
    _, handler, run = case

    def nested(ctx):
        with pytest.raises(IntegrityError), ctx.session.begin_nested():
            handler(ctx)
            ctx.session.execute(text("INSERT INTO public.write_probe SELECT * FROM write_probe"))
        return handler(ctx)

    assert not run(action=nested).replayed
    assert counts(migrator_engine, world) == [1, 1, 1, 1]
    with migrator_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM shared.write_guards")) == 0


# --- 공통 SAVEPOINT의 소유권과 반환값 ---------------------------------------------------------


class ProbeBase(DeclarativeBase):
    """앱 모델의 metadata와 섞이지 않는 테스트 전용 ORM."""


class ProbeRow(ProbeBase):
    __tablename__ = "write_probe"

    store_id: Mapped[UUID]
    id: Mapped[UUID] = mapped_column(primary_key=True)


def flush_duplicate(ctx):
    target = uuid4()
    ctx.session.add(ProbeRow(store_id=ctx.store_id, id=target))
    ctx.session.flush()
    ctx.session.expunge_all()
    ctx.session.add(ProbeRow(store_id=ctx.store_id, id=target))
    with pytest.raises(IntegrityError):
        ctx.session.flush()


def core_duplicate(ctx):
    with pytest.raises(IntegrityError):
        ctx.session.execute(text("INSERT INTO public.write_probe SELECT * FROM write_probe"))


CAUGHT_ERRORS = {"flush_error": flush_duplicate, "core_error": core_duplicate}
BROKEN_SAVEPOINTS = {
    "rollback": lambda ctx: ctx.session.get_nested_transaction().rollback(),
    "commit": lambda ctx: ctx.session.get_nested_transaction().commit(),
    "connection_rollback": lambda ctx: ctx.session.connection().get_nested_transaction().rollback(),
    "connection_commit": lambda ctx: ctx.session.connection().get_nested_transaction().commit(),
    "session_rollback": lambda ctx: ctx.session.rollback(),
    "sql_release": lambda ctx: ctx.session.execute(text("RELEASE SAVEPOINT sa_savepoint_1")),
    "sql_rollback": lambda ctx: ctx.session.execute(text("ROLLBACK")),
    "left_open": lambda ctx: ctx.session.begin_nested(),
    **CAUGHT_ERRORS,
}
ENDINGS = ("success", "write_again", "reject", "write_and_reject")


@pytest.mark.filterwarnings("ignore:nested transaction already deassociated")
@pytest.mark.parametrize(
    ("how", "ending"),
    # DB 오류를 잡고 바로 거부하는 것은 정상이라 아래 테스트에서 따로 검사한다.
    [
        (how, ending)
        for how in BROKEN_SAVEPOINTS
        for ending in ENDINGS
        if not (how in CAUGHT_ERRORS and ending == "reject")
    ],
)
@pytest.mark.parametrize("keyed", [True, False])
def test_handler_cannot_end_the_shared_savepoint(
    case, change, world, migrator_engine, keyed, how, ending
):
    """공통 SAVEPOINT가 끝난 뒤의 성공이나 거부를 믿으면 업무와 기록이 어긋난다."""
    _, handler, run = case

    def broken(ctx, *_):
        result = handler(ctx)
        BROKEN_SAVEPOINTS[how](ctx)
        if ending.startswith("write"):
            result = handler(ctx)
        if ending.endswith("reject"):
            raise writes.BusinessRejected("SOLD_OUT")
        return result

    with pytest.raises(Exception) as error:  # noqa: PT011 - 경로마다 예외 종류가 다르다.
        run(action=broken) if keyed else change(action=broken)
    if how in ("rollback", "commit", "left_open") and not ending.startswith("write"):
        assert "공통 SAVEPOINT" in str(error.value)
    assert counts(migrator_engine, world) == [0, 0, 0, 0]
    assert not run().replayed
    assert counts(migrator_engine, world) == [1, 1, 1, 1]


@pytest.mark.parametrize("failure", CAUGHT_ERRORS)
@pytest.mark.parametrize("keyed", [True, False])
def test_caught_database_error_can_still_be_rejected(
    case, change, world, migrator_engine, keyed, failure
):
    """중복을 DB 오류로 알아채고 거부하는 것은 정상이다. 업무 변경만 취소된다."""
    _, handler, run = case

    def duplicate(ctx, *_):
        handler(ctx)
        CAUGHT_ERRORS[failure](ctx)
        raise writes.BusinessRejected("DUPLICATE")

    outcome = run(action=duplicate) if keyed else change(action=duplicate)
    assert outcome == writes.Rejection("DUPLICATE", ())
    assert counts(migrator_engine, world) == [0, int(keyed), 0, 0]
    assert not run().replayed
    assert counts(migrator_engine, world) == [1, 1, 1, 1]


def add_to_stopped_session(ctx, _):
    ctx.session.add(ProbeRow(store_id=ctx.store_id, id=uuid4()))


def add_invalid_to_stopped_session(ctx, _):
    """남은 객체를 저장하려다 실패하면 정상 거부가 시스템 오류로 바뀐다."""
    ctx.session.add(ProbeRow(store_id=None, id=uuid4()))


def insert_row(ctx, connection):
    connection.execute(ProbeRow.__table__.insert().values(store_id=ctx.store_id, id=uuid4()))


def insert_in_connection_savepoint(ctx, connection):
    with connection.begin_nested():
        insert_row(ctx, connection)


def insert_and_leave_savepoint_open(ctx, connection):
    connection.begin_nested()
    insert_row(ctx, connection)


def insert_with_driver(ctx, connection):
    connection.connection.driver_connection.execute(
        "INSERT INTO public.write_probe VALUES (%s, %s)", (ctx.store_id, uuid4())
    )


def insert_then_fail(ctx, connection):
    insert_row(ctx, connection)
    with pytest.raises(IntegrityError):
        connection.execute(text("INSERT INTO public.write_probe SELECT * FROM write_probe"))


@pytest.mark.parametrize(
    "extra",
    [
        insert_row,
        insert_in_connection_savepoint,
        insert_and_leave_savepoint_open,
        insert_with_driver,
        insert_then_fail,
        add_to_stopped_session,
        add_invalid_to_stopped_session,
    ],
)
@pytest.mark.parametrize("keyed", [True, False])
def test_rejection_removes_changes_made_after_flush_failure(
    case, change, world, migrator_engine, keyed, extra
):
    """flush가 실패하면 Session만 멈춘다. 먼저 얻은 Connection으로 쓴 행도 남으면 안 된다."""
    _, handler, run = case

    def rejected(ctx, *_):
        connection = ctx.session.connection()
        handler(ctx)
        flush_duplicate(ctx)
        extra(ctx, connection)
        raise writes.BusinessRejected("DUPLICATE")

    for _attempt in range(2):
        outcome = run(action=rejected) if keyed else change(action=rejected)
        assert outcome == writes.Rejection("DUPLICATE", ())
        assert counts(migrator_engine, world) == [0, int(keyed), 0, 0]
    assert not run().replayed
    assert counts(migrator_engine, world) == [1, 1, 1, 1]


@pytest.mark.filterwarnings("ignore:transaction already deassociated")
@pytest.mark.parametrize("end", ["commit", "rollback"])
@pytest.mark.parametrize("keyed", [True, False])
def test_ending_the_transaction_after_flush_failure_is_not_a_rejection(
    case, change, world, migrator_engine, keyed, end
):
    """되돌릴 지점이 사라졌으면 정상 거부로 답하지 않고 시스템 오류로 끝낸다."""
    _, handler, run = case

    def ended(ctx, *_):
        connection = ctx.session.connection()
        handler(ctx)
        flush_duplicate(ctx)
        insert_row(ctx, connection)
        with suppress(DBAPIError):
            getattr(connection, end)()
        raise writes.BusinessRejected("DUPLICATE")

    with pytest.raises(Exception):  # noqa: B017, PT011 - 끝낸 방법마다 예외 종류가 다르다.
        run(action=ended) if keyed else change(action=ended)
    assert counts(migrator_engine, world) == [0, 0, 0, 0]
    assert not run().replayed


@pytest.mark.parametrize("keyed", [True, False])
def test_own_savepoint_can_recover_from_flush_failure(case, change, world, migrator_engine, keyed):
    _, handler, run = case

    def recovered(ctx, *_):
        own = ctx.session.begin_nested()
        flush_duplicate(ctx)
        own.rollback()
        with ctx.session.begin_nested():
            return handler(ctx)

    outcome = run(action=recovered) if keyed else change(action=recovered)
    assert not outcome.replayed
    assert counts(migrator_engine, world) == [1, int(keyed), 1, 1]


@pytest.mark.parametrize("keyed", [True, False])
def test_rejection_must_be_raised_not_returned(case, change, world, migrator_engine, keyed):
    _, handler, run = case

    def returned(ctx, *_):
        handler(ctx)
        return writes.Rejection("SOLD_OUT", ())

    with pytest.raises(TypeError, match="WriteSuccess"):
        run(action=returned) if keyed else change(action=returned)
    assert counts(migrator_engine, world) == [0, 0, 0, 0]
    assert not run().replayed
    assert counts(migrator_engine, world) == [1, 1, 1, 1]


# --- 키 없는 수정·삭제 -------------------------------------------------------------------------


@pytest.fixture
def change(case, world, unit_of_work):
    """기본은 world[0][0] 매장의 probe 한 건을 새로 넣는 변경이다."""
    _, handler, _ = case
    contract = writes.ChangeContract(
        "probe.update", frozenset({"id"}), {("probe.created", 1): frozenset({"id"})}
    )

    def run(*, action=lambda ctx, _: handler(ctx), version=1, spec=contract, source=None):
        return public.run_change(
            source or public.StoreAccess(unit_of_work),
            public.AuthenticatedUser(world[1][0]),
            world[0][0],
            public.Permission.MENU_WRITE,
            writes.ChangeRequest(spec, version, {"memo": "synthetic-only"}, uuid4()),
            action,
            hasher=writes.InputHasher(1, {1: bytes(range(32))}),
            clock=lambda: NOW,
        )

    return run


def test_change_records_evidence_without_a_key(change, world, migrator_engine):
    seen = []

    def action(ctx, version):
        seen.append(version)
        target = uuid4()
        ctx.session.execute(
            text("INSERT INTO public.write_probe VALUES (:s,:id)"),
            {"s": ctx.store_id, "id": target},
        )
        body = {"id": str(target)}
        event = writes.OutboxEvent("probe.created", 1, target, version + 1, body)
        return writes.WriteSuccess(200, body, "probe", target, events=(event,))

    receipt = change(action=action, version=7)
    assert (receipt.status, receipt.version, receipt.replayed, seen) == (200, None, False, [7])
    assert counts(migrator_engine, world) == [1, 0, 1, 1]
    (audit,) = rows(migrator_engine, world, "shared.audit_entries")
    assert (audit.operation, audit.actor_id) == ("probe.update", world[1][0])
    assert "synthetic-only" not in str(audit)


def test_change_rejection_and_failures_leave_nothing(change, case, world, migrator_engine):
    _, handler, _ = case

    def conflict(ctx, _):
        handler(ctx)
        raise writes.BusinessRejected("VERSION_CONFLICT")

    def undeclared(ctx, _):
        return replace(handler(ctx), body={"name": "x"})

    def unregistered_event(ctx, _):
        success = handler(ctx)
        return replace(success, events=(replace(success.events[0], type="other"),))

    assert change(action=conflict).code == "VERSION_CONFLICT"
    for action in (undeclared, unregistered_event):
        with pytest.raises(ValueError):
            change(action=action)
    assert counts(migrator_engine, world) == [0, 0, 0, 0]


def test_change_with_lost_acknowledgement_is_not_reported_as_failed_or_retried(
    change, world, migrator_engine, cut_commit, transaction_end
):
    marked, wait = transaction_end
    with pytest.raises(writes.ChangeUnconfirmed):
        change(source=cut_commit(deliver=True), action=marked)
    wait()
    assert counts(migrator_engine, world) == [1, 0, 1, 1]


def test_keyed_and_keyless_entries_reject_each_others_requests(case, change):
    req, _, run = case
    keyless = writes.ChangeContract("probe.update", frozenset({"id"}))
    with pytest.raises(TypeError):
        run(req=replace(req, contract=keyless))
    with pytest.raises(TypeError):
        change(spec=replace_with_keyed_contract(req))


def replace_with_keyed_contract(req):
    """ChangeRequest가 읽는 versioned만 흉내 낸 멱등 키 업무."""
    contract = replace(req.contract)
    object.__setattr__(contract, "versioned", True)
    return contract


# --- 응답 버전 --------------------------------------------------------------------------------


def test_old_result_version_replays_after_contract_moves_on(case, world, migrator_engine):
    req, handler, run = case
    original = run()
    both = replace(
        req.contract, results={1: frozenset({"id"}), 2: frozenset({"probe_id"})}, result_version=2
    )
    replay = run(req=replace(req, contract=both))
    assert (replay.body, replay.version, replay.replayed) == (original.body, 1, True)

    def new_shape(ctx):
        success = handler(ctx)
        return replace(success, body={"probe_id": success.body["id"]})

    fresh = replace(req, key="new", contract=both)
    assert run(req=fresh, action=new_shape).version == 2
    assert run(req=fresh).body.keys() == {"probe_id"}


@pytest.mark.parametrize(
    "results",
    [
        {2: frozenset({"probe_id"})},  # 이전 버전을 더는 지원하지 않는다.
        {1: frozenset({"other"}), 2: frozenset({"probe_id"})},  # 이전 버전의 필드를 철회했다.
    ],
)
def test_unsupported_result_is_refused_without_rerunning(case, world, migrator_engine, results):
    req, _, run = case
    original = run()
    newer = replace(req.contract, results=results, result_version=2)
    with pytest.raises(writes.ResultUnavailable) as error:
        run(req=replace(req, contract=newer))
    assert original.body["id"] not in str(error.value)
    assert counts(migrator_engine, world) == [1, 1, 1, 1]


# --- 보호 장치가 실제로 막는지 -----------------------------------------------------------------


@pytest.mark.parametrize("forged", [{"actor_id": uuid4()}, {"actor_type": "system"}])
def test_audit_actor_cannot_be_forged(case, world, unit_of_work, migrator_engine, forged):
    _, _, run = case
    run()
    (original,) = rows(migrator_engine, world, "shared.audit_entries")
    data = {k: v for k, v in original.items() if not k.endswith("_kst")} | {"id": uuid4()}
    with (
        pytest.raises(DBAPIError) as error,
        public.StoreAccess(unit_of_work).open(
            public.AuthenticatedUser(world[1][0]), world[0][0], public.Permission.MENU_WRITE
        ) as ctx,
    ):
        table = Base.metadata.tables["shared.audit_entries"]
        ctx.session.execute(table.insert().values(**data | forged))
    assert error.value.orig.sqlstate == "42501"


def test_stale_snapshot_isolation_is_refused(case, world, migrated_database, migrator_engine):
    _, _, run = case
    engine = create_db_engine(migrated_database.url)
    strict = engine.execution_options(isolation_level="REPEATABLE READ")
    try:
        with pytest.raises(RuntimeError, match="READ COMMITTED"):
            run(source=public.StoreAccess(UnitOfWork(create_session_factory(strict))))
    finally:
        engine.dispose()
    assert counts(migrator_engine, world) == [0, 0, 0, 0]


def test_cleanup_without_matching_policy_fails_loudly(case, world, migrator_engine):
    """RLS는 오류 없이 0행을 주므로 정리가 끝난 것처럼 보일 수 있다."""
    _, _, run = case
    run()
    with Session(migrator_engine) as session:
        session.execute(text("ALTER TABLE shared.idempotency_records FORCE ROW LEVEL SECURITY"))
        with pytest.raises(RuntimeError, match="policy"):
            prune_expired(session, world[0][0], clock=lambda: writes.expires_at(NOW))
        session.rollback()


def test_forged_missing_version_cannot_reach_handler(unit_of_work, world, migrator_engine):
    # Simulate an integration that skipped dataclass construction.
    request = writes.ChangeRequest(
        writes.ChangeContract("probe.delete", frozenset()), 1, {}, uuid4()
    )
    object.__setattr__(request, "expected_version", None)
    from restaurant.shared.db.writes import execute_change

    scope = WriteScope(world[0][0], world[1][0])
    with unit_of_work() as session, pytest.raises(writes.VersionRequired):
        execute_change(
            session,
            scope,
            request,
            lambda: pytest.fail("unexpected change"),
            hasher=writes.InputHasher(1, {1: bytes(range(32))}),
            clock=lambda: NOW,
            make_id=uuid4,
        )
    assert counts(migrator_engine, world) == [0, 0, 0, 0]


@pytest.mark.parametrize("operation", ["update", "delete"])
def test_atomic_version_check_allows_one_winner(change, world, migrator_engine, operation):
    target = uuid4()
    store = world[0][0]
    with migrator_engine.begin() as db:
        db.execute(
            text("INSERT INTO public.write_probe(store_id,id) VALUES(:s,:i)"),
            {"s": store, "i": target},
        )
    gate = threading.Barrier(2)
    spec = writes.ChangeContract(f"probe.{operation}", frozenset({"id"}))

    def edit(ctx, expected):
        gate.wait(timeout=10)
        action = (
            "UPDATE public.write_probe SET version=version+1"
            if operation == "update"
            else "DELETE FROM public.write_probe"
        )
        changed = ctx.session.scalar(
            text(action + " WHERE store_id=:s AND id=:i AND version=:v RETURNING id"),
            {"s": ctx.store_id, "i": target, "v": expected},
        )
        if changed is None:
            raise writes.BusinessRejected("VERSION_CONFLICT")
        return writes.WriteSuccess(200, {"id": str(target)}, "probe", target)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: change(action=edit, spec=spec), range(2)))
    assert sum(isinstance(result, writes.Receipt) for result in outcomes) == 1
    assert [r.code for r in outcomes if isinstance(r, writes.Rejection)] == ["VERSION_CONFLICT"]
    assert counts(migrator_engine, world) == [int(operation == "update"), 0, 1, 0]


def test_app_cannot_prune_expired_even_for_own_store(case, world, app_engine, migrator_engine):
    """App role must not acquire the worker's DELETE privilege (BASE-07)."""
    _, _, run = case
    run()
    stores, users = world
    with Session(app_engine) as session:
        assert session.scalar(text("SELECT current_user")) == "kino_app"
        session.execute(
            text("SELECT set_config('kino.user_id',:u,true),set_config('kino.store_id',:s,true)"),
            {"u": str(users[0]), "s": str(stores[0])},
        )
        assert (
            session.scalar(
                text(
                    "SELECT count(*) FROM shared.idempotency_records "
                    "WHERE store_id=:s AND expires_at<=:at"
                ),
                {"s": stores[0], "at": writes.expires_at(NOW)},
            )
            == 1
        )
        assert not session.scalar(
            text("SELECT has_table_privilege(current_user, 'shared.idempotency_records','DELETE')")
        )
        with pytest.raises(DBAPIError) as denied:
            session.execute(
                text(
                    "DELETE FROM shared.idempotency_records WHERE store_id=:store "
                    "AND actor_id=:actor"
                ),
                {"store": stores[0], "actor": users[0]},
            )
        assert denied.value.orig.sqlstate == "42501"
    assert counts(migrator_engine, world) == [1, 1, 1, 1]
