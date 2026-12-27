"""Single-process session directory. No plaintext device credentials in the journal."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import scrypt, sha256
from hmac import compare_digest
from secrets import token_hex
from threading import Lock
from uuid import UUID, uuid4

from restaurant.access.public import Permission
from restaurant.shared.clock import utc_now
from restaurant.workflows.operation_closing import ClosingTarget, PinEvidence

from core_api.kitchen_signals import Grant
from core_api.store_profile import Device, StoreProfile

COOKIE = "__Host-kino-device"


def digest(value):
    return sha256(value.encode()).hexdigest()


@dataclass(frozen=True)
class Lease:
    grant: Grant
    session: UUID
    use: str
    expires: datetime
    fingerprint: str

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
        current = {}
        with ops._open(Permission.ORDER_READ, read_only=True) as (_, tx):
            for key, d in self.devices.items():
                if lease := self._lease(d, tx.load(tx.store, "device-lease", key)):
                    current[key] = lease
        self._leases = current

    def require_live(self, tx, lease):
        grant = lease.grant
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

    def read(self, conn):
        values = [
            part.strip().partition("=")[2]
            for header in conn.headers.getlist("cookie")
            for part in header.split(";")
            if part.strip().partition("=")[0] == COOKIE
        ]
        if len(values) != 1 or len(values[0]) != 64:
            return None
        fingerprint = digest(values[0])
        for lease in self._leases.values():
            if compare_digest(lease.fingerprint, fingerprint) and self.find(lease.grant) == lease:
                return lease
        return None

    def issue(self, ops, device, code):
        d = self.devices.get(device)
        if not d or d.user != ops.user.id or not compare_digest(digest(code), d.code_hash):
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
        actual = scrypt(
            pin.encode(),
            salt=bytes.fromhex(self.profile.pin_salt),
            n=2**15,
            r=8,
            p=1,
            maxmem=64 * 1024**2,
        )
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
