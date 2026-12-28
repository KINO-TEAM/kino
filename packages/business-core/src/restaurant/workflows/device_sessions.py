"""Single-process session directory. No plaintext device credentials in the journal."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import scrypt, sha256
from hmac import compare_digest
from secrets import token_hex
from threading import Lock
from typing import Protocol
from uuid import UUID, uuid4

from restaurant.access.public import Permission, Role
from restaurant.inventory.public import activate_recipe, opening_balance, stock
from restaurant.orders.public import business_date_of
from restaurant.shared.clock import utc_now
from restaurant.workflows.operating import Operations
from restaurant.workflows.operation_closing import ClosingTarget, PinEvidence
from restaurant.workflows.operation_schema import require_store_schema


@dataclass(frozen=True)
class Grant:
    store: UUID
    user: UUID
    device: UUID
    epoch: int


class Device(Protocol):
    device: UUID
    user: UUID
    use: str
    epoch: int
    code_hash: str
    enroll_until: datetime


class StoreProfile(Protocol):
    store: UUID
    devices: tuple[Device, ...]
    lifetime: int
    pin_salt: str
    pin_hash: str


def pin_digest(pin: str, salt: bytes):
    return scrypt(pin.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024**2)


def prepare_store(ops: Operations, uow, recipes):
    with uow() as db:
        require_store_schema(db.connection())
    with ops._open(Permission.MENU_WRITE) as (_, tx):
        for key, opening in ops.rules.opening.items():
            opening_balance(tx, key, opening)
        for recipe in recipes:
            if activate_recipe(tx, recipe):
                tx.audit("recipe.activate", "accepted")


def digest(value):
    return sha256(value.encode()).hexdigest()


@dataclass(frozen=True)
class Lease:
    grant: Grant
    session: UUID
    use: str
    expires: datetime
    fingerprint: str = field(repr=False)

    def public(self):
        return dict(
            store=self.grant.store,
            device=self.grant.device,
            epoch=self.grant.epoch,
            session=self.session,
            use=self.use,
            expires_at=self.expires,
        )


class Directory:
    """All mutations are serialized. Authorization reads immutable copy-on-write snapshots."""

    def __init__(self, profile: StoreProfile):
        self.profile = profile
        self.devices = {d.device: d for d in profile.devices}
        self._leases = {}
        self._mutation = Lock()

    def _lease(self, device: Device, row):
        if row is None:
            return None
        epoch, principal, use, session, expires, fingerprint = row
        if (
            (epoch, principal, use) != (device.epoch, device.user, device.use)
            or not fingerprint
            or expires <= utc_now()
        ):
            return None
        grant = Grant(self.profile.store, principal, device.device, epoch)
        return Lease(grant, session, use, expires, fingerprint)

    def restore(self, ops):
        if ops.store != self.profile.store:
            raise PermissionError
        current = {}
        with ops._open(Permission.ORDER_READ, read_only=True) as (_, tx):
            for key, d in self.devices.items():
                if lease := self._lease(d, tx.load(tx.store, "device-lease", key)):
                    current[key] = lease
        self._leases = current

    def require_live(self, tx, lease):
        grant = lease.grant
        if grant.store != self.profile.store:
            raise PermissionError
        tx.check(grant.store, grant.user)
        row = tx.load(tx.store, "device-lease", grant.device)
        if self._lease(self.devices[grant.device], row) != lease or self.find(grant) != lease:
            raise PermissionError

    def find(self, grant):
        lease = self._leases.get(grant.device)
        if lease and lease.grant == grant and lease.expires > utc_now():
            return lease
        return None

    def active(self, store, user, session):
        return any(
            (lease.grant.store, lease.grant.user, lease.session) == (store, user, session)
            and lease.expires > utc_now()
            for lease in self._leases.values()
        )

    def validate(self, ops, lease):
        with ops._open(Permission.ORDER_READ, read_only=True) as (_, tx):
            self.require_live(tx, lease)

    def stock(self, ops, lease):
        if lease.use != "pos":
            raise PermissionError
        with ops._open(Permission.MENU_WRITE, read_only=True) as (ctx, tx):
            if ctx.role is not Role.OWNER:
                raise PermissionError
            self.require_live(tx, lease)
            day = business_date_of(tx.now, ctx.business_day_cutoff)
            rows = []
            for key, opening in ops.rules.opening.items():
                balance = opening_balance(tx, key, opening)
                rows.append(
                    dict(
                        name=key[0],
                        unit=key[1],
                        opening=opening,
                        reserved=balance.reserved,
                        consumed=balance.consumed,
                        available=balance.available,
                        count=dict(
                            store=str(tx.store),
                            session=str(lease.session),
                            day=day.isoformat(),
                            expected=balance.available + balance.reserved,
                            wasted=balance.wasted
                            if isinstance(balance, stock.CountedBalance)
                            else 0,
                            generation=balance.generation
                            if isinstance(balance, stock.CountedBalance)
                            else 0,
                        ),
                    )
                )
            self.require_live(tx, lease)
            return rows

    def read(self, raw):
        fingerprint = digest(raw)
        for lease in self._leases.values():
            if compare_digest(lease.fingerprint, fingerprint) and self.find(lease.grant) == lease:
                return lease
        return None

    def issue(self, ops, device, code):
        d = self.devices.get(device)
        if (
            ops.store != self.profile.store
            or not d
            or d.user != ops.user.id
            or not compare_digest(digest(code), d.code_hash)
        ):
            raise PermissionError
        raw = token_hex(32)
        with self._mutation:
            with ops._open(Permission.ORDER_READ) as (_, tx):
                prior = tx.load(tx.store, "device-lease", device)
                if (
                    tx.now >= d.enroll_until
                    or (prior and prior[0] >= d.epoch)
                    or tx.load(tx.store, "device-epoch", d.epoch) is not None
                    or tx.load(tx.store, "device-used", d.code_hash) is not None
                ):
                    raise PermissionError
                row = (
                    d.epoch,
                    d.user,
                    d.use,
                    uuid4(),
                    tx.now + timedelta(seconds=self.profile.lifetime),
                    digest(raw),
                )
                lease = self._lease(d, row)
                if not lease:
                    raise PermissionError
                tx.save(tx.store, "device-used", d.code_hash, True)
                tx.save(tx.store, "device-epoch", d.epoch, True)
                tx.save(tx.store, "device-lease", device, row)
                tx.audit("device.register", "accepted", str(device))
            self._leases = {**self._leases, device: lease}
        return raw, lease

    def revoke(self, ops, lease, device):
        with self._mutation:
            permission = (
                Permission.ORDER_READ if device == lease.grant.device else Permission.STORE_SETTINGS
            )
            with ops._open(permission) as (_, tx):
                self.require_live(tx, lease)
                previous = tx.load(tx.store, "device-lease", device)
                if not previous:
                    raise PermissionError
                tx.save(tx.store, "device-lease", device, (*previous[:-1], ""))
                tx.audit("device.revoke", "accepted", str(device))
                # Fail closed even if the connection drops while committing.
                self._leases = {k: v for k, v in self._leases.items() if k != device}

    def verify(self, ops, lease, pin, day=None):
        if lease.use != "pos" or ops.user.id != lease.grant.user:
            raise PermissionError
        # StoreTransaction locks writes by store, including the first absent key.
        # Reserve a try before doing the expensive hash outside the transaction.
        with ops._open(Permission.STORE_SETTINGS) as (ctx, tx):
            self.require_live(tx, lease)
            tries = tx.load(tx.store, "pin-attempts", tx.store) or ()
            recent = tuple(t for t in tries if t > tx.now - timedelta(minutes=5))
            if len(recent) >= 5:
                raise PermissionError
            tx.save(tx.store, "pin-attempts", tx.store, (*recent, tx.now))
            cutoff = ctx.business_day_cutoff
            started = tx.now
        actual = pin_digest(pin, bytes.fromhex(self.profile.pin_salt))
        valid = compare_digest(actual, bytes.fromhex(self.profile.pin_hash))
        with ops._open(Permission.STORE_SETTINGS) as (_, tx):
            self.require_live(tx, lease)
            if tx.now >= started + timedelta(seconds=30):
                raise PermissionError
            if valid:
                remaining = tuple(
                    t for t in tx.load(tx.store, "pin-attempts", tx.store) if t > started
                )
                tx.save(tx.store, "pin-attempts", tx.store, remaining)
            tx.audit("device.pin", "accepted" if valid else "denied", str(lease.grant.device))
            if day is not None:
                target = ClosingTarget(tx.store, tx.actor, lease.session, day, cutoff)
                evidence = PinEvidence(target, tx.now, tx.now + timedelta(seconds=30))
        if not valid:
            raise PermissionError
        return evidence if day is not None else None
