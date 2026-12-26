"""Only entry point. Bootstrap with the repository Python, run probes in the locked venv."""

import argparse
import os
import subprocess
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from restaurant.shared.db import (
    DatabaseSettings,
    UnitOfWork,
    create_db_engine,
    create_session_factory,
)
from sqlalchemy import text

from tests.db01.domain_replay import Placed, edit, order_pair, place, scoped
from tests.experiments.db.run import ROOT, cancellation, isolated, run_child

from .response import lost_ack

HERE = Path(__file__).resolve().parent
SAMPLES = 24


def seed(app, first, other):
    for order in (first, other):
        with scoped(app, order) as db:
            edit(db, order, key=uuid4(), expected=1, qty=1)
    for n in range(1, SAMPLES):
        receipt = place(first.service, first.item, key=f"relay-{n}")
        order = Placed(first.service, first.item, receipt.body)
        with scoped(app, order) as db:
            edit(db, order, key=uuid4(), expected=1, qty=1)
    with scoped(app, first) as db:
        events = db.execute(text("SELECT event_id FROM data01.outbox ORDER BY event_id")).scalars()
        ids = list(events)
        assert len(ids) == SAMPLES
    with scoped(app, other) as db:
        foreign = db.execute(text("SELECT event_id FROM data01.outbox")).scalar_one()
        assert foreign not in ids
    return ids, foreign


def experiment(settings, pending, compare):
    command.upgrade(Config(toml_file=ROOT / "pyproject.toml"), "head")
    url = DatabaseSettings().url
    app = create_db_engine(url)
    admin = create_db_engine(
        url.set(username="kino_migrator", password=settings["KINO_DB_MIGRATOR_PASSWORD"])
    )
    try:
        with order_pair(admin, UnitOfWork(create_session_factory(app))) as (first, other):
            ids, foreign = seed(app, first, other)
            with admin.begin() as db:
                db.exec_driver_sql((HERE / "relay.sql").read_text())
            lost_ack(app, first, other, ids[0])
            with scoped(app, other) as db:
                db.execute(
                    text("""
                    INSERT INTO data01.delivery(trial,store_id,consumer,event_id,due)
                    VALUES ('queue-cross',:s,'kitchen',:e,clock_timestamp())
                """),
                    dict(s=other.store, e=foreign),
                )
            env = {
                "PATH": os.environ["PATH"],
                "RELAY_PORT": settings["KINO_DB_PORT"],
                "RELAY_PASSWORD": settings["KINO_DB_APP_PASSWORD"],
                "RELAY_USER": str(first.service.user.id),
                "RELAY_ITEM": str(first.item),
                "RELAY_STORE": str(first.store),
                "RELAY_FOREIGN": str(foreign),
                "RELAY_EVENTS": ",".join(map(str, ids)),
            }

            def launch(mode, phase):
                cmd = [
                    str(HERE / ".venv/bin/python"),
                    "-m",
                    "tests.experiments.relay.bench",
                    mode,
                    phase,
                ]
                try:
                    run_child(cmd, env, pending)
                except subprocess.CalledProcessError as error:
                    if phase.startswith("crash-") and error.returncode == 71:
                        return
                    raise
                assert not phase.startswith("crash-"), "fault injection not reached"

            launch("direct", "baseline")
            if compare:
                launch("queue", "setup")
                launch("queue", "cross")
                with scoped(app, other) as db:
                    assert db.execute(
                        text("""
                        SELECT attempts,done FROM data01.delivery
                        WHERE trial='queue-cross' AND event_id=:e
                    """),
                        dict(e=foreign),
                    ).one() == (0, False)
                for mode in ("direct", "queue"):
                    for phase in (
                        "crash-before",
                        "crash-register",
                        "crash-commit",
                        "crash-apply",
                        "recover",
                        "timer",
                    ):
                        launch(mode, phase)
                for mode in ("direct", "queue", "direct-trace", "queue-trace"):
                    launch(mode, "measure")
                launch("queue-outage", "measure")
    finally:
        admin.dispose()
        app.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions are required")
    with cancellation() as pending, isolated(pending) as settings, patch.dict(os.environ, settings):
        experiment(settings, pending, args.compare)


if __name__ == "__main__":
    main()
