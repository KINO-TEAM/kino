"""Opt-in BRIDGE-01 binding to StoreAdapters and the store-scoped operational journal."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from uuid import UUID, uuid4

from kino_contracts.bridge import (
    BridgeAttempt,
    BridgeCopy,
    BridgeQueueItem,
    BridgeRegistration,
    BridgeResult,
)

from restaurant.access.public import Permission, StoreContext
from restaurant.workflows import slips
from restaurant.workflows.operating import Operations
from restaurant.workflows.operating_adapters import (
    Acknowledgement,
    Dispatch,
    Endpoint,
    StoreAdapters,
)
from restaurant.workflows.operation_slips import SlipRepository
from restaurant.workflows.relay import Route
from restaurant.workflows.slips import Slip


@dataclass(frozen=True)
class BridgeRead:
    """Only expose device outcomes with both existing bridge and slip permissions."""

    can_issue: Callable
    allow: Callable

    def statuses(self, ops, order, rows, can_read):
        from dataclasses import replace

        bridge = BridgeService(replace(ops, can_issue=self.can_issue), allow=self.allow)
        results = {}
        with ops._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
            if can_read(ctx) is not True:
                raise PermissionError
            for row in rows:
                copy = row.slip.id
                try:
                    slip, item = bridge._current(ctx, tx, copy, active=False)
                    bridge._authorize(ctx, "bridge.progress", item)
                except PermissionError:
                    continue
                if slip.order != order or slip != row.slip:
                    raise PermissionError
                results[copy] = item.status
        return results


@dataclass(frozen=True)
class BridgeService:
    """Server configuration only. The caller supplies verified permissions and transport."""

    ops: Operations
    allow: Callable[[StoreContext, str, object], bool] | None = None
    exchange: Callable[[BridgeAttempt, bool], BridgeResult] | None = None
    new_attempt: Callable[[], UUID] = uuid4
    confirm_reprint: Callable | None = None

    def routes(self) -> tuple[Route, ...]:
        if not all(
            map(callable, (self.allow, self.exchange, self.ops.can_issue, self.new_attempt))
        ):
            return ()
        return StoreAdapters(self.ops, allow=self.allow, bind=self.bind).routes(Route)

    def _authorize(self, ctx, action, subject):
        try:
            if callable(self.allow) and self.allow(ctx, action, subject) is True:
                return
        except Exception:
            # Permission callbacks may carry private verification details.
            pass
        raise PermissionError

    def registration(self, change: BridgeRegistration) -> None:
        change = BridgeRegistration.model_validate(change)
        store, device = change.store_id, change.device_id
        if store != self.ops.store:
            raise PermissionError
        with self.ops._open(Permission.STORE_SETTINGS) as (ctx, tx):
            action = "bridge." + change.action
            self._authorize(ctx, action, change)
            active = tx.load(store, "bridge-device", device)
            register = change.action == "register"
            if active is register:
                return
            # A revoked generation is a tombstone. New approvals require a fresh UUID.
            if (register and active is not None) or (not register and active is not True):
                raise PermissionError
            tx.save(store, "bridge-device", device, register)
            tx.audit(action, "registered" if register else "revoked", str(device))

    def _slip(self, ctx, tx, copy):
        if (
            type(copy) is not UUID
            or self.ops.can_issue is None
            or self.ops.can_issue(ctx) is not True
        ):
            raise PermissionError
        slip = tx.load(tx.store, "slip", copy)
        if type(slip) is not Slip or (slip.store, slip.id, slip.status) != (
            tx.store,
            copy,
            "unknown",
        ):
            raise PermissionError
        return slip

    def issue(self, request: slips.Issue, key: str, device: UUID) -> Slip:
        """Publish the copy, assignment and print signal in the same transaction."""
        with self.ops._open() as (ctx, tx):

            def confirm(latest, status):
                return (
                    self.confirm_reprint is not None
                    and self.confirm_reprint(ctx, latest, status, key, device) is True
                )

            slip = slips.issue(
                ctx, SlipRepository(tx, self.ops.can_issue, confirm), request, key=key
            )
            ref = BridgeCopy(store_id=tx.store, device_id=device, copy_id=slip.id)
            prior = tx.load(tx.store, "bridge-copy", slip.id)
            if prior is not None and prior != device:
                raise PermissionError
            self._assign(ctx, tx, ref)
            return slip

    def enqueue(self, ref: BridgeCopy) -> None:
        ref = BridgeCopy.model_validate(ref)
        with self.ops._open() as (ctx, tx):
            self._assign(ctx, tx, ref)

    def _assign(self, ctx, tx, ref):
        store, device, copy = ref.store_id, ref.device_id, ref.copy_id
        if store != self.ops.store:
            raise PermissionError
        self._authorize(ctx, "bridge.queue", ref)
        self._slip(ctx, tx, copy)
        if tx.load(store, "bridge-device", device) is not True:
            raise PermissionError
        prior = tx.load(store, "bridge-copy", copy)
        if prior is not None:
            if prior == device:
                return
            # Only explicit reassignment of a held, never reserved copy is possible.
            if tx.load(store, "bridge-device", prior) is not False:
                raise PermissionError
            self._authorize(ctx, "bridge.transfer", ref)
        if tx.load(store, "dispatch-target", ("receipt.print", copy)) is not None or (
            tx.load(store, "bridge-result", copy) is not None
        ):
            raise PermissionError
        tx.save(store, "bridge-copy", copy, device)
        tx.audit("bridge.queue", str(device), str(copy))

    def _current(self, ctx, tx, copy, *, active=True):
        slip = self._slip(ctx, tx, copy)
        device = tx.load(tx.store, "bridge-copy", copy)
        if type(device) is not UUID:
            raise PermissionError
        registered = tx.load(tx.store, "bridge-device", device)
        if type(registered) is not bool or (active and not registered):
            raise PermissionError
        ref = BridgeCopy(store_id=tx.store, device_id=device, copy_id=copy)
        prior = tx.load(tx.store, "bridge-result", copy)
        if prior is None:
            status = "queued" if registered else "held"
            return slip, BridgeQueueItem(**ref.model_dump(), status=status)
        attempt, status = prior
        return slip, BridgeResult(**ref.model_dump(), attempt_id=attempt, status=status)

    def progress(self, copy: UUID) -> BridgeQueueItem | BridgeResult:
        with self.ops._open() as (ctx, tx):
            _, item = self._current(ctx, tx, copy, active=False)
            self._authorize(ctx, "bridge.progress", item)
            return item

    def bind(self, store: UUID, destination: str, copy: UUID) -> Endpoint:
        if store != self.ops.store or destination != "bridge" or not callable(self.exchange):
            raise PermissionError
        with self.ops._open() as (ctx, tx):
            _, item = self._current(ctx, tx, copy)
            self._authorize(ctx, "bridge.bind", item)
        return Endpoint(
            store,
            destination,
            item.device_id,
            partial(self._dispatch, False, copy),
            partial(self._dispatch, True, copy),
        )

    def _dispatch(self, lookup: bool, copy: UUID, job: Dispatch) -> Acknowledgement:
        store = self.ops.store
        if self.exchange is None or job.store != store or job.entity != copy:
            raise PermissionError
        with self.ops._open() as (ctx, tx):
            slip, item = self._current(ctx, tx, copy)
            self._authorize(ctx, "receipt.print", job)
            pinned = tx.load(store, "dispatch-target", ("receipt.print", copy))
            expected = (job.key, slip.content.version, "bridge", item.device_id, None)
            if (
                pinned != expected
                or job.version != slip.content.version
                or job.endpoint != item.device_id
            ):
                raise PermissionError
            if isinstance(item, BridgeQueueItem):
                if lookup:
                    raise PermissionError
                attempt_id = self.new_attempt()
                if (
                    type(attempt_id) is not UUID
                    or tx.load(store, "bridge-attempt", attempt_id) is not None
                ):
                    raise PermissionError
                tx.save(store, "bridge-attempt", attempt_id, (copy, "reserved"))
                tx.save(store, "bridge-result", copy, (attempt_id, "unknown"))
                tx.audit("bridge.reserve", str(copy), str(attempt_id))
            else:
                if not lookup:
                    raise PermissionError
                if item.status in ("printed", "failed"):
                    return Acknowledgement(store, job.endpoint, job.key, copy, item.status)
                attempt_id = item.attempt_id
                claim = tx.load(store, "bridge-attempt", attempt_id)
                if claim != (copy, "claimed"):
                    # Close the unused reservation under the same lock as the first claim.
                    # A delayed packet must not start printing after manual reconciliation.
                    if claim == (copy, "reserved"):
                        tx.save(store, "bridge-attempt", attempt_id, (copy, "closed"))
                        tx.audit("bridge.close", str(copy), str(attempt_id))
                    return Acknowledgement(store, job.endpoint, job.key, copy, "manual")
            attempt = BridgeAttempt(
                store_id=store, device_id=item.device_id, copy_id=copy, attempt_id=attempt_id
            )
        # The authenticated transport runs only after commit and never receives a StoreContext.
        result = BridgeResult.model_validate(self.exchange(attempt, lookup))
        if result.model_dump(exclude={"status"}) != attempt.model_dump():
            raise PermissionError
        self.report(result)
        return Acknowledgement(store, job.endpoint, job.key, copy, result.status)

    def _match(self, ctx, tx, attempt):
        if attempt.store_id != tx.store:
            raise PermissionError
        _, item = self._current(ctx, tx, attempt.copy_id)
        if not isinstance(item, BridgeResult) or (item.device_id, item.attempt_id) != (
            attempt.device_id,
            attempt.attempt_id,
        ):
            raise PermissionError
        return item

    def claim(self, attempt: BridgeAttempt, lookup: bool) -> bool:
        """Reauthorize the authenticated device and commit its single use before local I/O."""
        attempt = BridgeAttempt.model_validate(attempt)
        if type(lookup) is not bool:
            raise PermissionError
        with self.ops._open() as (ctx, tx):
            self._authorize(ctx, "bridge.inspect" if lookup else "bridge.claim", attempt)
            item = self._match(ctx, tx, attempt)
            if item.status not in ("unknown", "waiting"):
                raise PermissionError
            prior = tx.load(tx.store, "bridge-attempt", item.attempt_id)
            expected = "claimed" if lookup else "reserved"
            if prior != (item.copy_id, expected):
                raise PermissionError
            if not lookup:
                tx.save(tx.store, "bridge-attempt", item.attempt_id, (item.copy_id, "claimed"))
                tx.audit("bridge.claim", str(item.device_id), str(item.attempt_id))
        return True

    def report(self, result: BridgeResult) -> None:
        result = BridgeResult.model_validate(result)
        with self.ops._open() as (ctx, tx):
            self._authorize(ctx, "bridge.report", result)
            item = self._match(ctx, tx, result)
            if tx.load(tx.store, "bridge-attempt", item.attempt_id) != (item.copy_id, "claimed"):
                raise PermissionError
            if result == item:
                return
            if item.status in ("printed", "failed"):
                raise ValueError("conflicting bridge result")
            tx.save(tx.store, "bridge-result", item.copy_id, (item.attempt_id, result.status))
            tx.audit("bridge.report", result.status, str(item.attempt_id))
