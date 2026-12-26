"""A single guarded write after comparing pure decisions. No scheduler or platform calls."""

from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb
from restaurant.workflows.ticket import Action, Ticket

from tests.experiments.db.run import check_cancelled

from .adapter import compare


def encode(ticket):
    return Jsonb({k: v for k, v in asdict(ticket).items() if k not in ("store", "order")})


class Ledger:
    def __init__(self, settings, pending, store):
        self.store, self.pending = store, pending
        self.compared = 0
        opts = dict(
            host="127.0.0.1",
            port=settings["KINO_DB_PORT"],
            dbname="kino_test",
            options="-c lock_timeout=5000 -c statement_timeout=10000",
        )
        with psycopg.connect(
            **opts, user="kino_migrator", password=settings["KINO_DB_MIGRATOR_PASSWORD"]
        ) as conn:
            conn.execute(Path(__file__).with_name("ticket.sql").read_text())
        self.opts = dict(**opts, user="kino_app", password=settings["KINO_DB_APP_PASSWORD"])

    @contextmanager
    def connect(self, store=None):
        check_cancelled(self.pending)
        # Each event starts with a new connection. Only committed state is available.
        with psycopg.connect(**self.opts) as conn:
            conn.execute("SELECT set_config('kino.store_id',%s,true)", (str(store or self.store),))
            yield conn

    def new(self, pizzas=2):
        oid = uuid4()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO ticket_test.board(store,oid,pizzas) VALUES (%s,%s,%s)",
                (self.store, oid, pizzas),
            )
        assert self.apply(oid, "accept", 0).state == "waiting"
        with self.connect(uuid4()) as other:
            assert not other.execute(
                "SELECT 1 FROM ticket_test.board WHERE oid=%s", (oid,)
            ).fetchone()
        return oid

    def check_isolation(self, oid):
        with self.connect(uuid4()) as db:
            for table in ("board", "extension", "ready"):
                assert not db.execute(
                    f"SELECT 1 FROM ticket_test.{table} WHERE oid=%s", (oid,)
                ).fetchone()
            assert (
                db.execute(
                    "UPDATE ticket_test.board SET retired=true WHERE oid=%s", (oid,)
                ).rowcount
                == 0
            )
            try:
                with db.transaction():
                    db.execute(
                        "INSERT INTO ticket_test.board(store,oid,pizzas) VALUES (%s,%s,2)",
                        (self.store, uuid4()),
                    )
            except psycopg.errors.InsufficientPrivilege:
                return
            raise AssertionError("Cross-store insert unexpectedly accepted")

    def bake(self, oid):
        assert self.apply(oid, "start", 0).state == "cooking"
        assert self.apply(oid, "insert", 0).due == 360

    def retire(self, oid, reason):
        # A later upstream cancellation or revision invalidates scheduled work, not history.
        with self.connect() as db:
            assert (
                db.execute(
                    """
                UPDATE ticket_test.board SET retired=true,revision=revision+%s,
                  generation=generation+1 WHERE store=%s AND oid=%s AND NOT retired
            """,
                    (int(reason == "revise"), self.store, oid),
                ).rowcount
                == 1
            )

    def read(self, oid):
        with self.connect() as db:
            revision, generation, body, count = db.execute(
                """
                SELECT revision,generation,snapshot,
                    (SELECT count(*) FROM ticket_test.ready WHERE store=b.store AND oid=b.oid)
                FROM ticket_test.board b WHERE store=%s AND oid=%s
            """,
                (self.store, oid),
            ).fetchone()
            row = Ticket(self.store, oid, **body)
            return revision, row.version, generation, row.actual, row.attempts, row.notice, count

    def apply(
        self,
        oid,
        name,
        now,
        *,
        seconds=0,
        key=None,
        version=None,
        generation=None,
        revision=1,
        route="platform",
        outcome="ok",
        gate=None,
    ):
        with self.connect() as db:
            if gate:
                gate.wait()
            ids = (self.store, oid)
            body, pizzas, rev, gen, retired, review = db.execute(
                """
                SELECT snapshot,pizzas,revision,generation,retired,review FROM ticket_test.board
                WHERE store=%s AND oid=%s FOR UPDATE
            """,
                ids,
            ).fetchone()
            before = Ticket(*ids, **body) if body else None
            if name == "extend":
                assert key and version is not None and generation is not None
                inputs = [str(oid), version, generation, revision, seconds]
                replay = db.execute(
                    "SELECT inputs,result FROM ticket_test.extension "
                    "WHERE store=%s AND request_key=%s",
                    (self.store, key),
                ).fetchone()
                if replay:
                    return Ticket(*ids, **replay[1]) if replay[0] == inputs else "KEY"
            if retired:
                return "RETIRED"
            if rev != revision:
                return "REVISION"
            if generation is not None and generation != gen:
                return "GENERATION"
            if version is None:
                version = before.version if before else 0
            prior = db.execute(
                "SELECT destination FROM ticket_test.ready WHERE store=%s AND oid=%s", ids
            ).fetchone()
            action = Action(*ids, version, name, seconds)
            match = compare(before, action, now, pizzas, outcome)
            self.compared += 1
            if isinstance(match, str):
                return match
            if prior and (review or prior[0] != route) and name in ("retry", "timer"):
                db.execute(
                    "UPDATE ticket_test.board SET review=true WHERE store=%s AND oid=%s", ids
                )
                return "ROUTE_REVIEW"
            delta = match.attempts - (before.attempts if before else 0)
            assert delta in (0, 1)
            if delta and not prior:
                assert match.attempts == 1
                db.execute(
                    "INSERT INTO ticket_test.ready VALUES (%s,%s,1,'ready',%s)", (*ids, route)
                )
            if name == "extend":
                db.execute(
                    "INSERT INTO ticket_test.extension VALUES (%s,%s,%s,%s,%s)",
                    (*ids, key, Jsonb(inputs), encode(match)),
                )
            generation_change = int(name in ("insert", "extend", "staff", "cancel"))
            db.execute(
                "UPDATE ticket_test.board SET snapshot=%s,generation=generation+%s "
                "WHERE store=%s AND oid=%s",
                (encode(match), generation_change, *ids),
            )
            return match
