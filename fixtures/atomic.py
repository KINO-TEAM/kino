"""Serialized synthetic unit of work. Test data only, no database."""

from contextlib import contextmanager
from threading import Lock
from types import SimpleNamespace


class Store:
    def __init__(self, grants, now, **settings):
        self.grants = grants
        self.now = now
        self.settings = settings
        self.rows = {}
        self.keys = {}
        self.audit = []
        self.events = []
        self.lock = Lock()

    def session(self, store, actor):
        return SimpleNamespace(store=store, actor=actor, transaction=self.transaction)

    @contextmanager
    def transaction(self, store, actor, operation):
        with self.lock:
            if (store, actor) not in self.grants:
                raise PermissionError
            with self.savepoint():
                yield self

    @contextmanager
    def savepoint(self):
        before = self.rows.copy(), self.keys.copy(), self.audit.copy(), self.events.copy()
        try:
            yield self
        except Exception:
            self.rows, self.keys, self.audit, self.events = before
            raise

    def load(self, store, kind, ref):
        return self.rows.get((store, kind, ref))

    def prior(self, scope):
        return self.keys.get(scope)

    def record(self, scope, command, result, reason):
        self.keys[scope] = (command, result)
        store, actor, operation, _ = scope
        self.audit.append((store, actor, operation, reason, self.now))

    def save(self, store, kind, ref, value):
        self.rows[store, kind, ref] = value

    def enqueue(self, event):
        self.events.append(event)

    def retire(self, event):
        self.events = [e for e in self.events if e != event]
