"""Disposable, synthetic checkpoint. Never load production data or executable objects."""

import json
from contextlib import contextmanager
from dataclasses import fields
from datetime import date, datetime
from uuid import UUID

from restaurant.integrations.public import links, ready
from restaurant.inventory import public as inventory
from restaurant.kitchen.public import ReadyIntent
from restaurant.shared.money import Money
from restaurant.workflows import (
    booking_push,
    pizza_batch,
    ready_notice,
    reservations,
    trace_lifetime,
    virtual_device,
)
from sqlalchemy import text

from fixtures.atomic import Store

# Wire tags are fixture-local. Unknown shapes fail closed instead of importing by name.
_TYPES = {
    cls.__module__ + "." + cls.__name__: cls
    for cls in (
        Money,
        pizza_batch.Price,
        pizza_batch.Plan,
        pizza_batch.Approval,
        inventory.Ingredient,
        inventory.Recipe,
        inventory.Selection,
        inventory.Requirements,
        virtual_device.Registry,
        virtual_device.DeviceResult,
        virtual_device.Action,
        trace_lifetime._Summary,
        trace_lifetime._Receipt,
        links.Source,
        links.Link,
        ReadyIntent,
        ready.Delivery,
        ready_notice.Request,
        reservations.Booking,
        reservations.Schedule,
        booking_push.Push,
        booking_push.Delivery,
    )
}


def encode(value):
    cls = type(value)
    if value is None or cls in (int, bool, str):
        return value
    if cls is UUID:
        return ["uuid", str(value)]
    if cls in (date, datetime):
        return [cls.__name__, value.isoformat()]
    if cls in (list, tuple, frozenset):
        return [cls.__name__, [encode(x) for x in value]]
    if cls is dict:
        return ["dict", [[encode(k), encode(v)] for k, v in value.items()]]
    if cls not in _TYPES.values():
        raise ValueError("unregistered fixture")
    return [
        cls.__module__ + "." + cls.__name__,
        {f.name: encode(getattr(value, f.name)) for f in fields(cls)},
    ]


def decode(value):
    if value is None or type(value) in (int, bool, str):
        return value
    tag, data = value
    scalar = {"uuid": UUID, "date": date.fromisoformat, "datetime": datetime.fromisoformat}
    if tag in scalar:
        return scalar[tag](data)
    if tag == "frozenset":
        return frozenset(decode(x) for x in data)
    if tag in ("list", "tuple"):
        return (list if tag == "list" else tuple)(decode(v) for v in data)
    if tag == "dict":
        return {decode(k): decode(v) for k, v in data}
    return _TYPES[tag](**{k: decode(v) for k, v in data.items()})


@contextmanager
def installed(engine):
    with engine.begin() as conn:
        if conn.scalar(text("select current_database()")) != "kino_test":
            raise PermissionError
        conn.exec_driver_sql("""
        CREATE SCHEMA hs_restart;
        CREATE TABLE hs_restart.state(store_id uuid PRIMARY KEY, checkpoint jsonb);
        GRANT USAGE ON SCHEMA hs_restart TO kino_app;
        GRANT SELECT,INSERT,UPDATE ON hs_restart.state TO kino_app;
        ALTER TABLE hs_restart.state ENABLE ROW LEVEL SECURITY;
        CREATE POLICY current_only ON hs_restart.state TO kino_app
          USING (store_id = (SELECT public.current_store_id()))
          WITH CHECK (store_id = (SELECT public.current_store_id()));
        """)
    try:
        yield
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql("DROP SCHEMA hs_restart CASCADE")


class RestartStore:
    """One test-granted actor. Store rows, audit, dedupe and pending events commit together."""

    def __init__(self, engine, store, actor, now, **settings):
        self.engine = engine
        self.store = store
        self.actor = actor
        self._grant = (store, actor)
        self.now = now
        self.settings = settings

    @contextmanager
    def transaction(self, store, actor, operation):
        if (store, actor) != self._grant:
            raise PermissionError
        with self.engine.begin() as conn:
            if conn.execute(text("select current_database(),current_user")).one() != (
                "kino_test",
                "kino_app",
            ):
                raise PermissionError
            conn.execute(
                text("select set_config('kino.store_id',:store,true)"), dict(store=str(store))
            )
            conn.execute(text("SET LOCAL lock_timeout='5s'"))
            conn.execute(
                text("INSERT INTO hs_restart.state(store_id) VALUES(:s) ON CONFLICT DO NOTHING"),
                dict(s=store),
            )
            payload = conn.execute(
                text("SELECT checkpoint FROM hs_restart.state WHERE store_id=:s FOR UPDATE"),
                dict(s=store),
            ).scalar_one()
            tx = Store({self._grant}, self.now, **self.settings)
            tx.conn = conn
            if payload is not None:
                tx.rows, tx.keys, tx.events, tx.audit = decode(payload)
            yield tx
            if any(key[0] != store for key in (*tx.rows, *tx.keys, *tx.audit)):
                raise PermissionError
            updated = encode((tx.rows, tx.keys, tx.events, tx.audit))
            if updated != payload:
                conn.execute(
                    text(
                        "UPDATE hs_restart.state SET checkpoint=CAST(:p AS jsonb) WHERE store_id=:s"
                    ),
                    dict(s=store, p=json.dumps(updated)),
                )

    def pending(self):
        with self.transaction(self.store, self.actor, "read") as tx:
            return list(tx.events)


class Copies:
    def __init__(self, session, allowed):
        self.session = session
        self.allowed = allowed

    def authorized(self, store, actor):
        return (store, actor) == (self.session.store, self.session.actor)

    def owns_copy(self, store, copy):
        return (store, copy) in self.allowed

    def load(self, store):
        with self.session.transaction(store, self.session.actor, "load") as tx:
            return tx.load(store, "devices", store)

    def compare_and_record(self, store, prior, state, event):
        with self.session.transaction(store, self.session.actor, "cas") as tx:
            if tx.load(store, "devices", store) != prior:
                raise virtual_device.QueueConflict
            tx.save(store, "devices", store, state)
            tx.audit.append(event)
