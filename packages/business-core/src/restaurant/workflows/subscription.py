"""SIM-14 serialized practice callbacks. Notifications never supply ticket contents."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class Session:
    store: UUID
    actor: UUID
    epoch: int


@dataclass(frozen=True)
class Ticket:
    store: UUID
    order: UUID
    number: int
    channel: str
    version: int
    status: str


class Subscription:
    def __init__(self, source):
        self.source = source
        self.session = None
        self.generation = 0
        self.detach = None
        self.rows = None
        self.minimum = {}
        self.loading = False

    def close(self):
        self.generation += 1
        self.rows = self.session = None
        self.minimum = {}
        self.loading = False
        detach, self.detach = self.detach, None
        if detach:
            detach()

    def _active(self, generation):
        if generation != self.generation or self.session is None:
            return False
        if self.source.authorized(self.session) is not True:
            self.close()
            return False
        return generation == self.generation

    def current(self):
        if self._active(self.generation) and self.rows is not None:
            return self.rows.copy()
        return None

    def connect(self, session):
        self.close()
        self.session = session
        generation = self.generation
        if not self._active(generation):
            raise PermissionError

        def notify(store, order, version):
            if not self._active(generation) or store != session.store:
                return
            if (
                not isinstance(order, UUID)
                or type(version) is not int
                or version <= self.minimum.get(order, 0)
            ):
                return
            self.minimum[order] = version
            if not self.loading:
                self.refresh()

        self.loading = True
        detach = self.source.subscribe(session, notify)
        if not self._active(generation):
            detach()
            return
        self.detach = detach
        self.loading = False
        self.refresh()

    def refresh(self):
        generation = self.generation
        if self.loading or not self._active(generation):
            return
        self.loading = True
        self.rows = None
        try:
            # One catch-up pass for a notification concurrent with pagination.
            # Remain unavailable on a persistent gap until the caller retries.
            for _ in range(2):
                latest = {}
                for page in self.source.pages(self.session):
                    if not self._active(generation):
                        return
                    for row in page:
                        if row.store != self.session.store:
                            self.close()
                            raise PermissionError
                        if type(row.version) is not int or row.version < 1:
                            return
                        old = latest.get(row.order)
                        if old and old.version == row.version and old != row:
                            return
                        if not old or row.version > old.version:
                            latest[row.order] = row
                if not self._active(generation):
                    return
                if all(k in latest and latest[k].version >= v for k, v in self.minimum.items()):
                    self.rows = latest
                    self.minimum = {k: r.version for k, r in latest.items()}
                    return
        finally:
            if generation == self.generation:
                self.loading = False
