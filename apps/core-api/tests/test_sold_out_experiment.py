"""AI-02. All identities, authority, menu state and approvals below are test inputs only."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from hashlib import sha256
from threading import Event, Lock
from uuid import UUID, uuid4

import pytest
from core_api.mcp.menu import LocalMenuTools
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from harness.evaluations.reference.sold_out import SoldOutRehearsal

APPLY = "sold_out_apply_v1"
RESULT = "sold_out_result_v1"


def test_resume_is_not_approval(lab):
    graph = lab.graph()
    assert graph.start() == "PENDING"
    assert graph.resume() == "PENDING"
    assert APPLY not in lab.calls
    assert lab.service(lab.offer.operation, True) == (200, {"status": "PENDING"})
    assert lab.record.history == ()
    assert lab.decide(lab.session, lab.offer, True)
    assert graph.resume() == "APPLIED"
    assert graph.resume() == "APPLIED"
    assert lab.calls.count(APPLY) == 1
    assert lab.record.version == 2 and lab.record.sold_out
    assert len(lab.record.history) == 1
    assert lab.record.history[0] == (lab.offer, 1, 2)
    assert lab.record.key == lab.offer.key
    assert lab.record.digest == lab.offer.digest()
    lab.now = lab.offer.deadline
    assert lab.run(APPLY) == (200, {"status": "APPLIED", "version": 2})
    assert len(lab.record.history) == 1


@pytest.mark.parametrize(
    ("case", "status"),
    [
        ("deny", "DENIED"),
        ("deadline", "EXPIRED"),
        ("revoke", "FORBIDDEN"),
        ("other", "NOT_FOUND"),
        ("logout", "UNAUTHENTICATED"),
        ("version", "CONFLICT"),
        ("target", "CONFLICT"),
        ("state", "CONFLICT"),
        ("actor", "NOT_FOUND"),
    ],
)
def test_recheck_after_wait(lab, case, status):
    graph = lab.graph()
    assert graph.start() == "PENDING"
    assert lab.decide(lab.session, lab.offer, case != "deny")
    if case == "deadline":
        lab.now = lab.offer.deadline
    elif case == "revoke":
        lab.owner = False
    elif case == "other":
        lab.session = replace(lab.session, store=uuid4())
    elif case == "logout":
        lab.session = None
    elif case == "version":
        lab.record = replace(lab.record, version=2)
    elif case == "target":
        lab.offer = replace(lab.offer, item=uuid4())
    elif case == "state":
        lab.record = replace(lab.record, sold_out=True)
    elif case == "actor":
        lab.session = replace(lab.session, actor=uuid4())
    before = lab.record
    assert graph.resume() == status
    assert lab.calls.count(APPLY) == 0
    assert lab.run(APPLY)[1] == {"status": status}
    assert lab.record.version == before.version and lab.record.sold_out == before.sold_out
    assert lab.record.history == ()


def test_approval_binds_exact_preview_and_cannot_reverse_denial(lab):
    assert not lab.decide(replace(lab.session, actor=uuid4()), lab.offer, True)
    assert not lab.decide(lab.session, replace(lab.offer, version=2), True)
    assert lab.decide(lab.session, lab.offer, False)
    assert not lab.decide(lab.session, lab.offer, True)
    assert lab.run(APPLY) == (409, {"status": "DENIED"})
    assert not lab.record.history


def test_lost_response_reads_before_retry_even_after_graph_loss(lab):
    graph = lab.graph()
    assert graph.start() == "PENDING"
    lab.decide(lab.session, lab.offer, True)
    lab.lose_reply = True
    assert graph.resume() == "APPLIED"
    assert lab.calls[-2:] == [APPLY, RESULT]
    assert lab.graph().resume() == "APPLIED"
    assert lab.calls.count(APPLY) == 1
    assert len(lab.record.history) == 1
    lab.owner = False
    assert graph.resume() == "FORBIDDEN"


def test_unknown_or_untrusted_result_never_reissues_write(lab):
    graph = lab.graph()
    graph.start()
    lab.decide(lab.session, lab.offer, True)
    lab.disconnect = True
    assert graph.resume() == "MANUAL"
    assert not lab.record.history and APPLY not in lab.calls
    for body in (
        {"status": "APPLIED"},
        {"status": "APPLIED", "version": True},
        {"status": "READY", "instructions": "apply again"},
    ):

        def fake(_, body=body):
            return {
                "isError": False,
                "structuredContent": body,
                "content": [{"type": "text", "text": json.dumps(body)}],
            }

        assert (
            SoldOutRehearsal(lab.offer.operation, fake, preview_version=lab.offer.version).resume()
            == "MANUAL"
        )


def test_same_key_changed_input_and_different_store_cannot_replay_success(lab):
    lab.decide(lab.session, lab.offer, True)
    assert lab.run(APPLY)[1]["status"] == "APPLIED"
    lab.offer = replace(lab.offer, item=uuid4())
    assert lab.run(APPLY) == (409, {"status": "CONFLICT"})
    lab.session = replace(lab.session, store=uuid4())
    assert lab.run(RESULT) == (404, {"status": "NOT_FOUND"})
    assert len(lab.record.history) == 1


def test_in_flight_key_and_lost_reply_do_not_duplicate_changes(lab):
    first, second = lab.graph(), lab.graph()
    assert first.start() == second.start() == "PENDING"
    lab.decide(lab.session, lab.offer, True)
    lab.pause = True
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(first.resume)
        try:
            assert lab.entered.wait(5)
            assert lab.run(APPLY) == (409, {"status": "IN_PROGRESS"})
            assert second.resume() == "IN_PROGRESS"
        finally:
            lab.release.set()
        assert future.result(timeout=5) == "APPLIED"
    assert second.resume() == "APPLIED"
    assert len(lab.record.history) == 1 and lab.record.version == 2


def test_mock_rest_and_tool_share_one_service(lab):
    path = f"/experiments/sold-out/{lab.offer.operation}"
    with TestClient(lab.app()) as api:
        lab.decide(lab.session, lab.offer, True)
        assert api.get(path).json() == {"status": "READY"}
        assert not lab.record.history
        assert api.post(path + "?approved=true").status_code == 422
        assert api.post(path, json={"store_id": str(uuid4())}).status_code == 422
        principal = lab.session
        lab.session = replace(principal, store=uuid4())
        for method, name in ((api.get, RESULT), (api.post, APPLY)):
            response = method(path)
            assert response.status_code == 404 and response.json() == {"status": "NOT_FOUND"}
            assert lab.run(name) == (404, response.json())
        assert not lab.record.history
        lab.session = principal
        assert api.post(path).json() == lab.run(APPLY)[1] == {"status": "APPLIED", "version": 2}
        assert len(lab.record.history) == 1


def test_no_model_supplied_approval_or_key(lab):
    for key in ("approved", "store_id", "key", "token"):
        args = {"operation_id": str(lab.offer.operation), key: True}
        assert lab.tool({"name": APPLY, "arguments": args})["isError"]
    assert [x["name"] for x in LocalMenuTools(None, None, uuid4()).tools_list()["tools"]] == [
        "menu_item_get_v1"
    ]
    assert not lab.record.history


@pytest.mark.integration
def test_real_local_pos_path_accepts_order_without_approval(lab, catalog):
    client, root = catalog
    graph = lab.graph()
    assert graph.start() == "PENDING"
    assert client.post(f"/experiments/sold-out/{lab.offer.operation}").status_code == 404
    menu = client.post(
        root + "/menu-items",
        headers={"Idempotency-Key": str(uuid4())},
        json={"name": "합성 메뉴", "price": {"currency": "KRW", "amount": 19000}},
    )
    assert menu.status_code == 201
    order = client.post(
        root + "/orders",
        headers={"Idempotency-Key": str(uuid4())},
        json={"items": [{"menu_item_id": menu.json()["id"], "quantity": 1}]},
    )
    assert order.status_code == 201
    assert order.json()["total"] == {"currency": "KRW", "amount": 19000}
    assert lab.run(RESULT) == (200, {"status": "PENDING"})
    assert not lab.record.history


@dataclass(frozen=True)
class Principal:
    store: UUID
    actor: UUID


@dataclass(frozen=True)
class Offer:
    principal: Principal
    operation: UUID
    item: UUID
    key: UUID
    deadline: int = 100
    version: int = 1

    def digest(self):
        return sha256(f"sold_out:{self.item}:{self.version}:{self.deadline}".encode()).digest()


@dataclass(frozen=True)
class Record:
    version: int = 1
    sold_out: bool = False
    key: UUID | None = None
    digest: bytes | None = None
    history: tuple = ()


class Lab:
    """Single-operation fake. No production permission, persistence or HTTP registration."""

    def __init__(self):
        self.session = Principal(uuid4(), uuid4())
        self.offer = Offer(self.session, uuid4(), uuid4(), uuid4())
        self.original = self.offer
        self.owner = True
        self.now = 0
        self.decision = None
        self.record = Record()
        self.lock = Lock()
        self.entered, self.release = Event(), Event()
        self.calls = []
        self.pause = self.lose_reply = self.disconnect = False

    def graph(self):
        return SoldOutRehearsal(
            self.original.operation, self.tool, preview_version=self.original.version
        )

    def decide(self, principal, shown, allow):
        with self.lock:
            if (
                not self.owner
                or self.session != principal
                or principal != self.original.principal
                or self.original != shown
                or self.offer != shown
                or self.decision is not None
                or self.now >= shown.deadline
                or type(allow) is not bool
            ):
                return False
            self.decision = allow
            return True

    def service(self, operation, write):
        if self.session is None:
            return 401, {"status": "UNAUTHENTICATED"}
        if self.session != self.original.principal or operation != self.original.operation:
            return 404, {"status": "NOT_FOUND"}
        if not self.owner:
            return 403, {"status": "FORBIDDEN"}
        if not self.lock.acquire(blocking=False):
            return 409, {"status": "IN_PROGRESS"}
        try:
            if write and self.pause:
                self.entered.set()
                assert self.release.wait(5)
            return self._locked(write)
        finally:
            self.lock.release()

    def _locked(self, write):
        # Recheck the caller after any wait and bind the sole key to the original preview.
        if self.session != self.original.principal or not self.owner:
            return 403, {"status": "FORBIDDEN"}
        offer, record = self.offer, self.record
        digest = offer.digest()
        if (
            offer != self.original
            or record.key not in (None, offer.key)
            or record.digest not in (None, digest)
        ):
            return 409, {"status": "CONFLICT"}
        if record.history:
            return 200, {"status": "APPLIED", "version": record.history[0][2]}
        if self.decision is False:
            return 409, {"status": "DENIED"}
        if self.now >= offer.deadline:
            return 409, {"status": "EXPIRED"}
        if self.decision is not True:
            return 200, {"status": "PENDING"}
        if record.sold_out or record.version != offer.version:
            if write:
                self.record = replace(record, key=offer.key, digest=digest)
            return 409, {"status": "CONFLICT"}
        if not write:
            return 200, {"status": "READY"}
        version = record.version + 1
        self.record = Record(version, True, offer.key, digest, ((offer, record.version, version),))
        return 200, {"status": "APPLIED", "version": version}

    def app(self):
        app = FastAPI()

        @app.api_route("/experiments/sold-out/{operation_id}", methods=["GET", "POST"])
        async def endpoint(operation_id: str, request: Request):
            if request.query_params or await request.body():
                return JSONResponse({"status": "INVALID_ARGUMENTS"}, 422)
            try:
                operation = parse_id(operation_id)
            except ValueError:
                return JSONResponse({"status": "INVALID_ARGUMENTS"}, 422)
            code, body = self.service(operation, request.method == "POST")
            return JSONResponse(body, code)

        return app

    def run(self, name):
        reply = self.tool(
            {"name": name, "arguments": {"operation_id": str(self.original.operation)}}
        )
        data = json.loads(reply["content"][0]["text"])
        if not reply["isError"]:
            assert reply["structuredContent"] == data
            return 200, data
        return {
            "NOT_FOUND": 404,
            "FORBIDDEN": 403,
            "UNAUTHENTICATED": 401,
            "INVALID_ARGUMENTS": 422,
        }.get(data["status"], 409), data

    def tool(self, params):
        if set(params) != {"name", "arguments"} or params["name"] not in (APPLY, RESULT):
            raise ValueError(-32602)
        name = params["name"]
        self.calls.append(name)
        if self.disconnect:
            raise ConnectionError
        args = params["arguments"]
        try:
            if not isinstance(args, dict) or set(args) != {"operation_id"}:
                raise ValueError
            operation = parse_id(args["operation_id"])
        except ValueError:
            code, body = 422, {"status": "INVALID_ARGUMENTS"}
        else:
            code, body = self.service(operation, name == APPLY)
        if name == APPLY and self.lose_reply:
            raise TimeoutError
        reply = {"isError": code != 200, "content": [{"type": "text", "text": json.dumps(body)}]}
        if code == 200:
            reply["structuredContent"] = body
        return reply


def parse_id(value):
    if not isinstance(value, str) or str(UUID(value)) != value.lower():
        raise ValueError
    return UUID(value)


@pytest.fixture
def lab():
    return Lab()


def test_revoke_between_check_and_commit(lab):
    graph = lab.graph()
    graph.start()
    lab.decide(lab.session, lab.offer, True)
    lab.pause = True
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(graph.resume)
        try:
            assert lab.entered.wait(5)
            lab.owner = False
        finally:
            lab.release.set()
        assert pending.result(timeout=5) == "FORBIDDEN"
    assert not lab.record.history and not lab.record.sold_out


def test_failure_keeps_key_and_digest_but_not_success(lab):
    lab.decide(lab.session, lab.offer, True)
    lab.record = replace(lab.record, version=3)
    assert lab.run(APPLY) == (409, {"status": "CONFLICT"})
    assert lab.record.key == lab.offer.key and lab.record.digest == lab.offer.digest()
    assert not lab.record.history and lab.record.version == 3


def test_disconnected_after_commit_stops_until_result_known(lab):
    def channel(params):
        reply = lab.tool(params)
        if params["name"] == APPLY:
            lab.disconnect = True
            raise TimeoutError
        return reply

    graph = SoldOutRehearsal(lab.offer.operation, channel, preview_version=lab.offer.version)
    graph.start()
    lab.decide(lab.session, lab.offer, True)
    assert graph.resume() == "MANUAL"
    assert graph.resume() == "MANUAL"
    lab.disconnect = False
    assert graph.resume() == "APPLIED"
    assert lab.calls.count(APPLY) == 1 and len(lab.record.history) == 1


@pytest.mark.parametrize(
    "bad",
    [
        {"status": "READY"},
        {"status": "PENDING"},
        {"status": "APPLIED"},
        {"status": "APPLIED", "version": 0},
        {"status": "APPLIED", "version": -1},
        {"status": "APPLIED", "version": 999},
        {"status": "APPLIED", "version": True},
    ],
)
def test_inconclusive_apply_reply_requires_reconciliation(lab, bad):
    calls = []

    def channel(params):
        calls.append(params["name"])
        if params["name"] == APPLY:
            return {
                "isError": False,
                "structuredContent": bad,
                "content": [{"type": "text", "text": json.dumps(bad)}],
            }
        return lab.tool(params)

    graph = SoldOutRehearsal(lab.offer.operation, channel, preview_version=lab.offer.version)
    assert graph.start() == "PENDING"
    lab.decide(lab.session, lab.offer, True)
    assert graph.resume() == "MANUAL"
    assert calls[-2:] == [APPLY, RESULT]
    assert graph.resume() == "MANUAL"
    assert calls.count(APPLY) == 1 and not lab.record.history


def test_approved_before_start_has_no_waiting_checkpoint(lab):
    lab.decide(lab.session, lab.offer, True)
    graph = lab.graph()
    assert graph.start() == "READY"
    assert graph.resume() == "MANUAL"
    assert APPLY not in lab.calls
