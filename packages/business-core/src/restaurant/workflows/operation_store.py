"""Core-side PostgreSQL adapter for one authenticated store transaction."""

from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import text

from restaurant.integrations.public import links
from restaurant.inventory.public import stock
from restaurant.kitchen.public import ReadyIntent, Ticket
from restaurant.shared.idempotency import KeyReused, validate_key
from restaurant.workflows.operation_codec import dumps, loads
from restaurant.workflows.reservations import Schedule

ORIGIN = datetime(1970, 1, 1, tzinfo=UTC)


class StoreTransaction:
    def __init__(self, ctx, clock, *, read_only=False, **settings):
        self.db = ctx.session
        self.store = ctx.store_id
        self.actor = ctx.user.id
        self.rejected = None
        # Serialize short read/modify/write groups, including absent keys. Never hold during I/O.
        self.db.execute(text("SET LOCAL lock_timeout = '5s'"))
        self.db.execute(
            text(
                "SELECT pg_advisory_xact_lock_shared(hashtextextended(:k,0))"
                if read_only
                else "SELECT pg_advisory_xact_lock(hashtextextended(:k,0))"
            ),
            dict(k="kino_ops:" + str(self.store)),
        )
        self.now = clock()
        if self.now.utcoffset() is None:
            raise ValueError("timezone required")
        self.settings = dict(settings, origin=ORIGIN, cutoff=ctx.business_day_cutoff)

    def check(self, store, actor):
        if (store, actor) != (self.store, self.actor):
            raise PermissionError

    @contextmanager
    def transaction(self, store, actor, operation):
        self.check(store, actor)
        yield self

    def savepoint(self):
        return self.db.begin_nested()

    def load(self, store, kind, ref):
        self.check(store, self.actor)
        row = self.db.scalar(
            text("""SELECT value FROM kino_ops.entries
            WHERE store_id=:s AND kind=:k AND ref=CAST(:r AS jsonb)"""),
            dict(s=store, k=kind, r=dumps(ref)),
        )
        return loads(row, store) if row is not None else None

    def save(self, store, kind, ref, value):
        self.check(store, self.actor)
        if getattr(value, "store", store) != store:
            raise PermissionError
        due = None
        if kind in ("ticket", "balance", "stock-event", "sale"):
            self.db.execute(
                text("""INSERT INTO kino_ops.changes
              (store_id,actor_id,kind,ref,snapshot)
              VALUES(:s,:a,:k,CAST(:r AS jsonb),CAST(:v AS jsonb))"""),
                dict(s=store, a=self.actor, k=kind, r=dumps(ref), v=dumps(value)),
            )
        if isinstance(value, Schedule) and not value.released:
            due = value.due
        if isinstance(value, Ticket):
            if value.state == "baking" and value.notice == "idle" and value.due is not None:
                due = datetime.fromtimestamp(value.due, UTC)
            self.signal("kitchen.changed", value.order, value.version)
        self.db.execute(
            text("""INSERT INTO kino_ops.entries(store_id,kind,ref,value,due_at,on_board)
            VALUES(:s,:k,CAST(:r AS jsonb),CAST(:v AS jsonb),:due,:visible)
            ON CONFLICT (store_id,kind,ref) DO UPDATE
            SET value=excluded.value,due_at=excluded.due_at,on_board=excluded.on_board"""),
            dict(
                s=store,
                k=kind,
                r=dumps(ref),
                v=dumps(value),
                due=due,
                visible=isinstance(value, Ticket)
                and value.state in ("waiting", "cooking", "baking"),
            ),
        )

    def reminder_bookings(self):
        """Include released notifications. Restrict the v1 projection to waiting tickets."""
        rows = self.db.execute(
            text("""SELECT b.ref,b.value,s.value,t.value
            FROM kino_ops.entries b JOIN kino_ops.entries s
              ON s.store_id=b.store_id AND s.ref=b.ref AND s.kind='sale'
            JOIN kino_ops.entries t
              ON t.store_id=b.store_id AND t.ref=b.ref AND t.kind='ticket'
            WHERE b.store_id=:store AND b.kind='booking'
              AND b.value #>> '{data,1,due,1}' IS NOT NULL
              AND t.value #>> '{data,1,state}' = 'waiting'
            ORDER BY CAST(b.value #>> '{data,1,at,1}' AS timestamptz), b.ref LIMIT 51"""),
            dict(store=self.store),
        )
        for ref, booking, sale, ticket in rows:
            yield tuple(loads(v, self.store) for v in (ref, booking, sale, ticket))

    def pending_bookings(self):
        """The upcoming alarm window. Never claim or quarantine rows from a read."""
        rows = self.db.execute(
            text("""SELECT b.ref,b.value,b.due_at,s.value
            FROM kino_ops.entries b JOIN kino_ops.entries s
              ON s.store_id=b.store_id AND s.ref=b.ref AND s.kind='sale'
            WHERE b.store_id=:store AND b.kind='booking' AND b.due_at IS NOT NULL
            ORDER BY b.due_at,b.ref LIMIT 51"""),
            dict(store=self.store),
        )
        for ref, value, due, sale in rows:
            yield loads(ref, self.store), loads(value, self.store), due, loads(sale, self.store)

    def due(self, kind, limit):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("batch limit")
        rows = self.db.execute(
            text("""SELECT ref,value FROM kino_ops.entries
            WHERE store_id=:s AND kind=:k AND due_at<=:now ORDER BY due_at,ref LIMIT :n"""),
            dict(s=self.store, k=kind, now=self.now, n=limit),
        )
        items = []
        for ref, value in rows:
            try:
                item = loads(value, self.store)
                if not isinstance(item, Ticket if kind == "ticket" else Schedule):
                    raise ValueError
                items.append(item)
            except (ValueError, TypeError, KeyError, PermissionError):
                import json

                self.db.execute(
                    text("""UPDATE kino_ops.entries SET due_at=NULL
                    WHERE store_id=:s AND kind=:k AND ref=CAST(:r AS jsonb)"""),
                    dict(s=self.store, k=kind, r=json.dumps(ref)),
                )
                self.audit("due." + kind, "quarantined")
        return items

    def defer(self, kind, ref, version):
        key = (kind, ref, version)
        attempts = (self.load(self.store, "deferred", key) or 0) + 1
        self.save(self.store, "deferred", key, attempts)
        if attempts >= 4:
            self.db.execute(
                text("""UPDATE kino_ops.entries SET due_at=NULL
                WHERE store_id=:s AND kind=:k AND ref=CAST(:r AS jsonb)"""),
                dict(s=self.store, k=kind, r=dumps(ref)),
            )
            self.audit("due." + kind, "manual", str(ref))
            return
        self.db.execute(
            text("""UPDATE kino_ops.entries SET due_at= :now + interval '1 minute'
            WHERE store_id=:s AND kind=:kind AND ref=CAST(:ref AS jsonb)"""),
            dict(s=self.store, kind=kind, ref=dumps(ref), now=self.now),
        )
        self.audit("due." + kind, "blocked", str(ref))

    def _identity(self, scope):
        store, actor, operation, key = scope
        self.check(store, actor)
        validate_key(key)
        return dict(s=store, a=actor, op=operation, key=sha256(key.encode()).hexdigest())

    def prior(self, scope):
        row = self.db.execute(
            text("""SELECT request,result FROM kino_ops.commands
            WHERE store_id=:s AND actor_id=:a AND operation=:op AND key_id=:key"""),
            self._identity(scope),
        ).one_or_none()
        if row is not None:
            return (
                loads(row.request, self.store),
                None if row.result is None else loads(row.result, self.store),
            )
        return None

    def record(self, scope, command, result, reason):
        params = self._identity(scope)
        row = self.db.execute(
            text("""INSERT INTO kino_ops.commands AS previous
            (store_id,actor_id,operation,key_id,request,result)
            VALUES (:s,:a,:op,:key,CAST(:request AS jsonb),CAST(:result AS jsonb))
            ON CONFLICT (store_id,actor_id,operation,key_id) DO UPDATE SET result=excluded.result
            WHERE previous.request=excluded.request AND previous.result IS NULL"""),
            dict(params, request=dumps(command), result=None if result is None else dumps(result)),
        )
        if row.rowcount != 1:
            raise KeyReused
        self.audit(params["op"], reason, params["key"])
        if result is None:
            self.rejected = (scope, command, None, reason)

    def audit(self, operation, outcome, key=None):
        self.db.execute(
            text("""INSERT INTO kino_ops.history
            (store_id,actor_id,operation,key_id,outcome) VALUES(:s,:a,:op,:key,:result)"""),
            dict(s=self.store, a=self.actor, op=operation, key=key, result=outcome),
        )

    def signal(self, topic, entity, version):
        self.db.execute(
            text("""INSERT INTO kino_ops.signals
            (store_id,signal_id,topic,entity,version) VALUES (:s,:id,:topic,:ref,:v)
            ON CONFLICT (store_id,topic,entity,version) DO NOTHING"""),
            dict(s=self.store, id=uuid4(), topic=topic, ref=entity, v=version),
        )

    def enqueue(self, event):
        if getattr(event, "store", self.store) != self.store:
            raise PermissionError
        if isinstance(event, Schedule):
            self.signal("booking.due", event.ref, event.version)
        elif isinstance(event, stock.ShortageNotice):
            self.signal("inventory.shortage", event.order, event.revision)
        elif isinstance(event, ReadyIntent):
            self.signal("kitchen.ready", event.order, 1)
        elif isinstance(event, links.Link) and event.source.store == self.store:
            self.signal("external.linked", event.order, event.version)
        else:
            raise ValueError("unsupported delivery")

    def retire(self, event):
        if not isinstance(event, Schedule) or event.store != self.store:
            raise PermissionError
        self.db.execute(
            text("""UPDATE kino_ops.signals SET retired=true
            WHERE store_id=:s AND topic='booking.due' AND entity=:ref AND version=:v"""),
            dict(s=self.store, ref=event.ref, v=event.version),
        )

    def board(self):
        rows = self.db.execute(
            text("""SELECT t.ref,t.value,s.value FROM kino_ops.entries t
           LEFT JOIN kino_ops.entries s ON s.store_id=t.store_id AND s.ref=t.ref AND s.kind='sale'
           WHERE t.store_id=:s AND t.kind='ticket' AND t.on_board ORDER BY t.ref"""),
            dict(s=self.store),
        )
        for ref, ticket, sale in rows:
            yield loads(ref, self.store), loads(ticket, self.store), loads(sale, self.store)
