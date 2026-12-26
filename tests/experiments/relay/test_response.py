"""No queue dependencies. Run the existing SIM-13 dispatcher against a delayed receipt."""

from uuid import uuid4

from restaurant.shared.delivery import Delivery, Dispatcher

from .response import Endpoint


class MemoryQueue:
    def __init__(self, row):
        self.row = row

    def load(self, store, event):
        if (store, event) == (self.row.store, self.row.event):
            return self.row

    def swap(self, before, after, actor):
        if before != self.row:
            return False
        self.row = after
        return True


def test_unknown_response_is_queried_even_when_status_is_delayed():
    row = Delivery(uuid4(), uuid4(), 4)
    actor = uuid4()
    queue = MemoryQueue(row)
    target = Endpoint(row.store, row.event)
    dispatcher = Dispatcher(row.store, queue, target, frozenset([actor]))
    assert dispatcher.send(row.event) == "unknown"
    assert dispatcher.send(row.event) == "quarantined"
    assert dispatcher.send(row.event) == "quarantined"
    target.visible = True
    assert dispatcher.retry(row.event, actor) == "sent"
    assert dispatcher.send(row.event) == "sent"
    assert target.calls == queue.row.attempts == 1
