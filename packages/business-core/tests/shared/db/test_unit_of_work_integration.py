"""공통 칸 타입과 트랜잭션을 실제 PostgreSQL에서 확인한다. 테이블은 테스트 안에서만 만든다."""

from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID

import pytest
from restaurant.shared.db import Base, UuidPk, kst_of
from restaurant.shared.money import Money
from sqlalchemy import MetaData, func, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.schema import CreateSchema, DropSchema

pytestmark = pytest.mark.integration
SCHEMA = "foundation_probe"
AT = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)


class ProbeBase(DeclarativeBase):
    """제품 metadata를 건드리지 않도록 규칙만 같은 별도 Base."""

    metadata = MetaData(schema=SCHEMA, naming_convention=Base.metadata.naming_convention)
    type_annotation_map = Base.type_annotation_map
    __mapper_args__ = Base.__mapper_args__


class Probe(ProbeBase):
    __tablename__ = "probes"

    id: Mapped[UuidPk]
    name: Mapped[str] = mapped_column(unique=True)
    price_amount: Mapped[Money]
    created_at: Mapped[datetime]
    created_at_kst: Mapped[datetime] = kst_of("created_at")


class VersionedProbe(ProbeBase):
    """계약의 version처럼 모델이 자기 mapper 설정을 더하는 경우."""

    __tablename__ = "versioned_probes"

    id: Mapped[UuidPk]
    name: Mapped[str]
    version: Mapped[int] = mapped_column()
    created_at: Mapped[datetime]
    created_at_kst: Mapped[datetime] = kst_of("created_at")
    __mapper_args__ = {**Base.__mapper_args__, "version_id_col": version}


@pytest.fixture(autouse=True)
def probe_table(migrator_engine):
    with migrator_engine.begin() as connection:
        connection.execute(CreateSchema(SCHEMA))
        ProbeBase.metadata.create_all(connection)
        connection.execute(text(f"GRANT USAGE ON SCHEMA {SCHEMA} TO kino_app"))
        for table in ("probes", "versioned_probes"):
            connection.execute(
                text(f"GRANT SELECT, INSERT, UPDATE ON {SCHEMA}.{table} TO kino_app")
            )
    yield
    with migrator_engine.begin() as connection:
        connection.execute(DropSchema(SCHEMA, cascade=True))


def probe(name: str, at: datetime = AT) -> Probe:
    return Probe(name=name, price_amount=Money.won(12000), created_at=at)


def count(unit_of_work) -> int:
    with unit_of_work() as session:
        return session.scalar(select(func.count()).select_from(Probe))


def test_block_end_commits_and_result_stays_readable(unit_of_work):
    with unit_of_work() as session:
        saved = probe("a")
        session.add(saved)
    assert saved.id.version == 7
    with unit_of_work() as session:
        loaded = session.get(Probe, saved.id)
        assert isinstance(loaded.id, UUID)
        assert loaded.price_amount == Money.won(12000)


def test_exception_rolls_back_every_change(unit_of_work):
    with pytest.raises(RuntimeError, match="stop"):
        with unit_of_work() as session:
            session.add(probe("a"))
            session.flush()
            session.add(probe("b"))
            session.flush()
            raise RuntimeError("stop")
    assert count(unit_of_work) == 0


def test_failed_commit_leaves_the_pool_usable(unit_of_work, app_engine):
    with pytest.raises(IntegrityError):
        with unit_of_work() as session:
            session.add_all([probe("same"), probe("same")])
    assert count(unit_of_work) == 0
    assert app_engine.pool.checkedout() == 0


def test_transaction_setting_does_not_leak_to_the_next_unit_of_work(unit_of_work):
    """PR 2의 매장 문맥이 기대는 성질: 트랜잭션 범위 설정은 연결 재사용 뒤 남지 않는다."""
    current = text("SELECT pg_backend_pid(), current_setting('kino.probe', true)")
    with unit_of_work() as session:
        session.execute(text("SELECT set_config('kino.probe', 'first', true)"))
        first_pid, first = session.execute(current).one()
    with unit_of_work() as session:
        second_pid, second = session.execute(current).one()
    assert first_pid == second_pid
    assert (first, second or None) == ("first", None)


def test_both_times_are_stored_and_kst_is_nine_hours_ahead(unit_of_work):
    with unit_of_work() as session:
        session.add(
            probe("a", at=datetime(2026, 12, 17, 0, 0, tzinfo=timezone(timedelta(hours=9))))
        )
    with unit_of_work() as session:
        row = session.scalars(select(Probe)).one()
        assert row.created_at == AT
        assert row.created_at.utcoffset() == timedelta(0)
        assert row.created_at_kst == datetime(2026, 12, 17, 0, 0)


def test_kst_follows_when_utc_changes(unit_of_work):
    with unit_of_work() as session:
        session.add(probe("a"))
    with unit_of_work() as session:
        session.scalars(select(Probe)).one().created_at = AT + timedelta(hours=1)
    with unit_of_work() as session:
        assert session.scalars(select(Probe)).one().created_at_kst == datetime(2026, 12, 17, 1, 0)


def test_kst_cannot_be_written_directly(unit_of_work):
    with unit_of_work() as session:
        session.add(probe("a"))
    with pytest.raises(ProgrammingError) as error:
        with unit_of_work() as session:
            session.execute(text(f"UPDATE {SCHEMA}.probes SET created_at_kst = now()"))
    assert error.value.orig.sqlstate == "428C9"  # generated_always


def test_sum_of_money_column_is_money(unit_of_work):
    with unit_of_work() as session:
        session.add_all([probe("a"), probe("b")])
    with unit_of_work() as session:
        assert session.scalar(select(func.sum(Probe.price_amount))) == Money.won(24000)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"name": "renamed"}, datetime(2026, 12, 17, 0, 0)),
        ({"created_at": AT + timedelta(hours=1)}, datetime(2026, 12, 17, 1, 0)),
    ],
)
def test_kst_is_readable_after_an_update_block(unit_of_work, change, expected):
    with unit_of_work() as session:
        session.add(probe("a"))
    with unit_of_work() as session:
        row = session.scalars(select(Probe)).one()
        for name, value in change.items():
            setattr(row, name, value)
    assert row.created_at_kst == expected


def test_kst_is_readable_after_updating_a_versioned_row(unit_of_work):
    with unit_of_work() as session:
        session.add(VersionedProbe(name="a", created_at=AT))
    with unit_of_work() as session:
        row = session.scalars(select(VersionedProbe)).one()
        row.name = "b"
    assert (row.version, row.created_at_kst) == (2, datetime(2026, 12, 17, 0, 0))


def test_database_error_does_not_show_statement_parameters(unit_of_work):
    """PostgreSQL 원문의 DETAIL은 별개다(security-reliability.md의 후속 안건)."""
    with pytest.raises(IntegrityError) as caught:
        with unit_of_work() as session:
            session.add(probe("a"))
            session.flush()
            session.execute(
                text(f"INSERT INTO {SCHEMA}.probes (id, name) VALUES (:id, :name)"),
                {"id": None, "name": "010-1234"},
            )
    assert "SQL parameters hidden" in str(caught.value)
    assert "parameters: {" not in str(caught.value)
