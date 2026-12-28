"""Use only the migrated disposable database, synthetic menu and mock user credentials."""

from datetime import UTC, datetime, timedelta
from hashlib import scrypt, sha256
from pathlib import Path
from secrets import token_hex
from time import monotonic, sleep
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from core_api.main import create_app
from core_api.store_install import COOKIE
from core_api.store_profile import StoreProfile
from fastapi.testclient import TestClient
from pydantic import SecretStr
from restaurant.access.public import DevTokens
from restaurant.shared.idempotency import InputHasher
from restaurant.workflows.device_sessions import Directory

pytestmark = pytest.mark.integration
ORIGIN = "https://test.invalid"
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def installation(catalog, members, migrated_database, migrator_engine):
    from core_api.store_install import install_store

    client, root = catalog
    owner = members["owner"]
    device = uuid4()
    code = token_hex(32)
    salt = token_hex(16)
    pin = "523498"
    digest = scrypt(
        pin.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=64 * 1024**2
    ).hex()
    created = client.post(
        root + "/menu-items",
        headers={"Idempotency-Key": str(uuid4())},
        json={"name": "L", "price": {"currency": "KRW", "amount": 21000}},
    )
    item = created.json()["id"]
    profile = dict(
        store=members["store"],
        worker=owner,
        origin=ORIGIN,
        pin_salt=salt,
        pin_hash=digest,
        interval=0.15,
        devices=[
            dict(
                device=device,
                user=owner,
                epoch=7,
                code_hash=sha256(code.encode()).hexdigest(),
                enroll_until=datetime.now(UTC) + timedelta(minutes=4),
                use="pos",
            )
        ],
        stock=[dict(name="도우", unit="g", quantity=900)],
        recipes=[
            dict(
                item=item,
                variant="L",
                version=1,
                pizza=True,
                ingredients=[dict(name="도우", unit="g", quantity=415)],
            )
        ],
    )
    tokens = DevTokens(SecretStr("t" * 40))

    def build():
        app = create_app(
            migrated_database,
            token_verifier=tokens,
            input_hasher=InputHasher(active=1, keys={1: b"h" * 32}),
        )
        install_store(app, StoreProfile.model_validate(profile))
        return TestClient(
            app,
            base_url=ORIGIN,
            headers={"origin": ORIGIN, "authorization": "Bearer " + tokens.issue(owner)},
        )

    with migrator_engine.connect() as db:
        assert db.exec_driver_sql("SELECT current_database()").scalar_one() == "kino_test"
        assert db.exec_driver_sql("SELECT to_regnamespace('kino_ops')").scalar_one() is None
    with pytest.raises(RuntimeError), build():
        pytest.fail("must reject missing migration")
    command.upgrade(Config(str(ROOT / "deploy/optional/operations.ini")), "head")
    try:
        yield build, root, profile, dict(device=str(device), code=code), pin, tokens
    finally:
        with migrator_engine.begin() as db:
            db.exec_driver_sql("DROP SCHEMA kino_ops CASCADE")
            db.exec_driver_sql("DROP TABLE public.kino_ops_revision")


def test_order_lifecycle_and_revocation(installation, members):
    build, root, profile, enroll, pin, tokens = installation
    reg = root + "/devices/session"
    board = root + "/kitchen/7"
    shift = root + "/devices/shift"
    with build() as c:
        assert c.get(shift).status_code == 403
        assert c.get(board).status_code == 403
        assert (
            c.post(reg, json=enroll, headers={"Origin": "https://evil.invalid"}).status_code == 403
        )
        wrong = {"authorization": "Bearer " + tokens.issue(members["staff"])}
        assert c.post(reg, json=enroll, headers=wrong).status_code == 403
        enrolled = c.post(reg, json=enroll)
        assert enrolled.status_code == 200 and enrolled.json()["epoch"] == 7
        assert enroll["code"] not in enrolled.text and "HttpOnly" in enrolled.headers["set-cookie"]
        assert c.post(reg, json=enroll).status_code == 403
        res = c.post(
            root + "/orders",
            headers={"Idempotency-Key": str(uuid4())},
            json={"items": [{"menu_item_id": profile["recipes"][0]["item"], "quantity": 1}]},
        )
        assert res.status_code == 201
        order = res.json()["id"]
        until = monotonic() + 5
        while not c.get(board).json() and monotonic() < until:
            sleep(0.05)
        assert c.get(board).json()[0]["order"] == order
        desk = root + "/desk/orders/" + order
        assert c.get(desk).status_code == 200 and c.get(desk, headers=wrong).status_code == 403
        scope = {"X-Kino-Session": enrolled.json()["session"]}
        assert c.get(desk + "/reservation", headers=scope).json()["reservation"] is None
        assert c.get(desk + "/reservation", headers=scope | wrong).status_code == 403
        assert c.get(desk + "/slips", headers=scope).status_code == 403
        stock = root + "/devices/stock"
        rows = c.get(stock)
        assert rows.headers["cache-control"] == "no-store"
        assert rows.json()[0]["reserved"] == 415
        counted = rows.json()[0]["count"]
        assert (
            counted["session"] == scope["X-Kino-Session"]
            and counted["store"] == enrolled.json()["store"]
        )
        assert counted["expected"] == 900 and counted["wasted"] == 0
        assert c.get(shift + "?day=2026-12-01").status_code == 403
        assert c.get(shift, headers={"Origin": "https://evil.invalid"}).status_code == 403
        result = c.get(shift)
        assert result.headers["cache-control"] == "no-store"
        snapshot = result.json()
        assert snapshot["session"] == enrolled.json()["session"]
        assert snapshot["store"] == enrolled.json()["store"]
        assert snapshot["usage"] == [dict(name="도우", unit="g", reserved=415, consumed=0)]
        assert snapshot["load"]["waiting"] == 1
        assert snapshot["checks"] == []
        for revision, action in enumerate(("start", "insert", "staff"), 1):
            response = c.post(
                board + "/" + order,
                json=dict(action=action, version=revision),
                headers={"Idempotency-Key": action},
            )
            assert response.status_code == 204
        assert c.get(stock).json()[0]["consumed"] == 415
        assert c.get(stock).json()[0]["count"]["expected"] == 485
        evidence = desk + "/evidence"
        assert c.get(evidence, headers=scope | wrong).status_code == 403
        assert c.get(evidence, headers=scope).json()["ready"] == dict(
            state="queued", attempts=0, version=1
        )
        assert c.get(evidence, headers=scope).json()["reminder"] is None
        snapshot = c.get(shift).json()
        assert snapshot["usage"] == [dict(name="도우", unit="g", reserved=0, consumed=415)]
        assert snapshot["load"]["waiting"] == 0
        assert snapshot["checks"] == []
        body = dict(
            window=str(uuid4()),
            sheet=1,
            include=["order"],
            target=dict(kind="selected", order_id=order, expected_revision=1),
        )
        query = {k: v for k, v in body.items() if k != "target"}
        body.update(c.post(root + "/facts/7/questions", json=query).json())
        assert c.post(root + "/facts/7", json=body).json()["order_id"] == order
        day = c.app.state.store_worker.operations.business_day()
        closing = root + "/devices/closing/" + day.isoformat()
        assert c.post(closing, json={"pin": "000000"}).status_code == 403
        assert c.post(closing, json={"pin": pin}).json()["total"] == 21000
        saved = dict(c.cookies)
    profile["stock"][0]["quantity"] = 901
    with pytest.raises(RuntimeError, match="opening stock changed"), build():
        pytest.fail("must reject changing opening stock after consumption")
    profile["stock"][0]["quantity"] = 900
    with build() as c:
        c.cookies.update(saved)
        row = c.get(stock).json()[0]
        assert (row["opening"], row["consumed"], row["available"]) == (900, 415, 485)
        assert (
            c.post(root + "/devices/" + enroll["device"] + "/revoke", json={"pin": pin}).status_code
            == 204
        )
        c.cookies.update(saved)
        assert c.get(board).status_code == 403
        assert c.post(reg, json=enroll).status_code == 403
    with build() as c:
        c.cookies.update(saved)
        assert c.get(board).status_code == 403


def test_access_scopes_and_profile_change(installation):
    build, root, profile, enroll, pin, _ = installation
    profile["devices"][0]["use"] = "kitchen"
    with build() as c:
        assert c.post(root + "/devices/session", json=enroll).status_code == 200
        assert c.get(root + "/kitchen/7").status_code == 200
        assert c.get(root + "/devices/stock").status_code == 403
        assert c.get(root + "/devices/shift").status_code == 403
        assert c.get(root + "/desk/orders/" + str(uuid4())).status_code == 403
        saved = dict(c.cookies)
    profile["devices"][0]["use"] = "pos"
    with build() as c:
        c.cookies.update(saved)
        assert c.get(root + "/devices/stock").status_code == 403
        assert c.get(root + "/devices/shift").status_code == 403


def test_reject_missing_stock_and_changed_recipe(installation):
    build, _, profile, *_ = installation
    with build():
        pass
    profile["recipes"][0]["ingredients"][0]["quantity"] = 416
    with pytest.raises(RuntimeError), build():
        pytest.fail("same version cannot change quantities")
    profile["stock"][0]["name"] = "치즈"
    with pytest.raises(ValueError):
        build()


def test_failed_pin_budget_survives_restart_and_logout_drops_session(installation):
    build, root, _, enroll, pin, _ = installation
    with build() as c:
        assert c.post(root + "/devices/session", json=enroll).status_code == 200
        day = c.app.state.store_worker.operations.business_day()
        path = root + "/devices/closing/" + day.isoformat()
        for _ in range(5):
            denial = c.post(path, json={"pin": "000000"})
            assert denial.status_code == 403 and "000000" not in denial.text
        saved = dict(c.cookies)
    with build() as c:
        c.cookies.update(saved)
        assert c.post(path, json={"pin": pin}).status_code == 403
        assert c.get("/v1/store/session").json()["use"] == "pos"
        assert c.delete(root + "/devices/session").status_code == 204
        c.cookies.update(saved)
        assert c.get("/v1/store/session").status_code == 403


def test_display_cannot_write_or_obtain_order_context(installation):
    build, root, profile, enroll, _, _ = installation
    profile["devices"][0]["use"] = "display"
    with build() as c:
        assert c.post(root + "/devices/session", json=enroll).status_code == 200
        assert c.get(root + "/kitchen/7").status_code == 200
        assert (
            c.post(
                root + "/kitchen/7/" + str(uuid4()),
                json=dict(action="start", version=1),
                headers={"Idempotency-Key": "try"},
            ).status_code
            == 403
        )
        assert (
            c.post(
                root + "/facts/7/questions",
                json=dict(window=str(uuid4()), sheet=1, include=["order"]),
            ).status_code
            == 403
        )
        assert c.get(root + "/devices/stock").status_code == 403
        assert c.get(root + "/devices/shift").status_code == 403


def test_recheck_durable_revoke_and_reject_duplicate_credentials(installation):
    build, root, profile, enroll, _, _ = installation
    with build() as c:
        endpoint = root + "/devices/session"
        code = enroll["code"]
        raw = '{"device":"' + enroll["device"] + '","code":"ignored","code":"' + code + '"}'
        result = c.post(endpoint, content=raw, headers={"content-type": "application/json"})
        assert result.status_code == 403 and code not in result.text
        assert c.post(endpoint, json=enroll).status_code == 200
        # A second directory commits a revocation without touching the HTTP process cache.
        ops = c.app.state.store_worker.operations
        second = Directory(StoreProfile.model_validate(profile))
        second.restore(ops)
        lease = second.read(c.cookies[COOKIE])
        assert lease is not None
        second.revoke(ops, lease, lease.grant.device)
        assert c.get(root + "/devices/shift").status_code == 403
        assert c.get(root + "/kitchen/7").status_code == 403
        assert c.get(root + "/desk/orders/" + str(uuid4())).status_code == 403


def test_other_store_cannot_replay_registration_or_read_stock(installation, members):
    from restaurant.access.public import AuthenticatedUser
    from restaurant.workflows.operating import Operations

    build, root, profile, enroll, pin, _ = installation
    other = members["other"]
    foreign = "/v1/stores/" + str(other) + "/devices"
    with build() as c:
        assert c.post(foreign + "/session", json=enroll).status_code == 403
        assert c.post(root + "/devices/session", json=enroll).status_code == 200
        assert c.get(foreign + "/stock").status_code == 403
        assert c.get(foreign + "/shift").status_code == 403
        assert (
            c.post(foreign + "/" + enroll["device"] + "/revoke", json=dict(pin=pin)).status_code
            == 403
        )
        assert c.get(root + "/devices/stock").status_code == 200
        ops = c.app.state.store_worker.operations
        from dataclasses import replace

        b = Operations(
            ops.access, AuthenticatedUser(members["both"]), other, replace(ops.rules, store=other)
        )
        second = Directory(StoreProfile.model_validate(dict(profile, store=other)))
        second.restore(b)
        assert second.read(c.cookies[COOKIE]) is None
        with pytest.raises(PermissionError):
            Directory(StoreProfile.model_validate(profile)).restore(b)
        # Even a prior successful login must not avoid a later roster check.
        saved = dict(c.cookies)
    profile["devices"][0]["epoch"] += 1
    with build() as c:
        c.cookies.update(saved)
        assert c.get("/v1/store/session").status_code == 403
        assert c.post(root + "/devices/session", json=enroll).status_code == 403


def test_two_device_revocation_and_concurrent_pin_limit(installation, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Lock

    from restaurant.workflows import device_sessions

    build, root, profile, enroll, pin, _ = installation
    device, code = uuid4(), token_hex(32)
    profile["devices"].append(
        dict(
            profile["devices"][0],
            device=device,
            code_hash=sha256(code.encode()).hexdigest(),
            epoch=8,
            use="kitchen",
        )
    )
    with build() as c:
        endpoint = root + "/devices/session"
        assert c.post(endpoint, json=dict(device=str(device), code=code)).status_code == 200
        kitchen = dict(c.cookies)
        c.cookies.clear()
        assert c.post(endpoint, json=enroll).status_code == 200
        pos = dict(c.cookies)
        target = root + "/devices/" + str(device) + "/revoke"
        assert c.post(target, json=dict(pin=pin)).status_code == 204
        c.cookies.clear()
        c.cookies.update(kitchen)
        assert c.get(root + "/kitchen/8").status_code == 403
        c.cookies.clear()
        c.cookies.update(pos)
        assert c.get(root + "/kitchen/7").status_code == 200
        closing = root + "/devices/closing/2026-12-01"
        lock = Lock()
        calls = []
        original = device_sessions.scrypt

        def tracked(*args, **kwargs):
            with lock:
                calls.append(True)
            return original(*args, **kwargs)

        monkeypatch.setattr(device_sessions, "scrypt", tracked)
        with ThreadPoolExecutor(max_workers=3) as pool:
            assert (
                list(
                    pool.map(
                        lambda _: c.post(closing, json=dict(pin="000000")).status_code, range(7)
                    )
                )
                == [403] * 7
            )
        assert len(calls) == 5
        assert c.post(closing, json=dict(pin=pin)).status_code == 403
