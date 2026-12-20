"""Local MCP tool boundary. Only the integration tests open synthetic stores."""

import json
from uuid import uuid4

import pytest
from core_api.mcp.menu import InvalidParams, LocalMenuTools
from restaurant.access.public import PermissionDeniedError, StoreAccess
from sqlalchemy import text


def lookup(item_id, **extra):
    return {"name": "menu_item_get_v1", "arguments": {"item_id": item_id, **extra}}


def failure(code):
    return {"isError": True, "content": [{"type": "text", "text": code}]}


def test_only_one_narrow_tool_is_discoverable():
    tools = LocalMenuTools(None, None, uuid4())
    [item] = tools.tools_list()["tools"]
    assert item["name"] == "menu_item_get_v1"
    assert item["inputSchema"]["additionalProperties"] is False
    assert item["inputSchema"]["required"] == ["item_id"]
    assert set(item["inputSchema"]["properties"]) == {"item_id"}
    assert set(item["outputSchema"]["properties"]) == {
        "id",
        "name",
        "price",
        "sale_status",
        "version",
    }
    assert tools.tools_call(lookup(str(uuid4())), token="invalid") == failure("UNAUTHENTICATED")


@pytest.mark.parametrize(
    "params",
    [
        None,
        {},
        {"name": "menu_item_get_v1", "arguments": []},
        dict(lookup(str(uuid4())), store_id=str(uuid4())),
        dict(lookup(str(uuid4())), name="sold_out_apply_v1"),
        {"name": "sql", "arguments": {"query": "SELECT 1"}},
    ],
)
def test_protocol_errors_do_not_dispatch(params):
    with pytest.raises(InvalidParams) as exc:
        LocalMenuTools(None, None, uuid4()).tools_call(params, token=None)
    assert exc.value.code == -32602


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"item_id": 1},
        {"item_id": str(uuid4()).replace("-", "")},
        {"item_id": "SELECT 1"},
        {"item_id": str(uuid4()), "store_id": str(uuid4())},
        {"item_id": str(uuid4()), "sql": "SELECT 1"},
        {"item_id": str(uuid4()), "token": "claimed"},
    ],
)
def test_tool_rejects_injected_context_before_authentication(args):
    result = LocalMenuTools(None, None, uuid4()).tools_call(
        {"name": "menu_item_get_v1", "arguments": args}, token=None
    )
    assert result == failure("INVALID_ARGUMENTS")


@pytest.mark.parametrize(
    ("error", "code"),
    [(PermissionDeniedError(), "FORBIDDEN"), (RuntimeError("private details"), "INTERNAL_ERROR")],
)
def test_failures_expose_only_codes(error, code):
    class FailingVerifier:
        def verify(self, token):
            raise error

    tools = LocalMenuTools(None, FailingVerifier(), uuid4())
    assert tools.tools_call(lookup(str(uuid4())), token="synthetic") == failure(code)


@pytest.mark.integration
def test_rest_and_local_tool_repeat_with_membership_rechecked(catalog, members, migrator_engine):
    client, root = catalog
    state = client.app.state
    tokens = state.token_verifier
    access = StoreAccess(state.unit_of_work)

    def tools(store):
        return LocalMenuTools(access, tokens, members[store])

    response = client.post(
        root + "/menu-items",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "name": "피자 (명령 아님)",
            "price": {"amount": 21900, "currency": "KRW"},
            "sale_status": "sold_out",
        },
    )
    assert response.status_code == 201
    item_id = response.json()["id"]
    params = lookup(item_id)
    staff = tokens.issue(members["staff"])
    headers = {"Authorization": f"Bearer {staff}"}
    url = root + "/menu-items/" + item_id
    rest = client.get(url, headers=headers)
    assert rest.status_code == 200
    fields = {"id", "name", "price", "sale_status", "version"}
    expected = {k: rest.json()[k] for k in fields}
    local = tools("store")
    first = local.tools_call(params, token=staff)
    assert first["isError"] is False
    assert first["structuredContent"] == expected
    [block] = first["content"]
    assert block["type"] == "text" and json.loads(block["text"]) == expected
    assert staff not in json.dumps(first)
    assert local.tools_call(params, token=staff) == first
    assert local.tools_call(params, token="invalid") == failure("UNAUTHENTICATED")
    assert local.tools_call(params, token=None) == failure("UNAUTHENTICATED")

    other = tools("other")
    other_url = f"/v1/stores/{members['other']}/menu-items/{item_id}"
    for who, code in (("staff", "STORE_NOT_FOUND"), ("both", "MENU_ITEM_NOT_FOUND")):
        token = tokens.issue(members[who])
        denied = client.get(other_url, headers={"Authorization": f"Bearer {token}"})
        assert denied.status_code == 404 and denied.json()["code"] == code
        assert other.tools_call(params, token=token) == failure(code)
    assert local.tools_call(params, token=staff) == first

    with migrator_engine.begin() as db:
        db.execute(
            text("DELETE FROM access.memberships WHERE store_id=:store AND user_id=:staff"),
            {"store": members["store"], "staff": members["staff"]},
        )
    assert local.tools_call(params, token=staff) == failure("STORE_NOT_FOUND")
    assert client.get(url, headers=headers).json()["code"] == "STORE_NOT_FOUND"


@pytest.mark.integration
def test_default_app_does_not_mount_experimental_tools(catalog):
    client, _ = catalog
    assert client.post("/mcp", json={"method": "tools/list"}).status_code == 404
    assert not any("mcp" in path for path in client.app.openapi()["paths"])
    assert not hasattr(client.app.state, "mcp")
