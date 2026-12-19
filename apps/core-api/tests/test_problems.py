"""Response boundaries don't echo failing input, even from error handlers."""

from uuid import UUID, uuid4

import pytest
from core_api.main import create_app
from fastapi import HTTPException
from fastapi.testclient import TestClient
from kino_contracts.common import Problem
from restaurant.shared.db import DatabaseSettings
from sqlalchemy.exc import SQLAlchemyError

MARKER = "sensitive-probe-value"


@pytest.fixture
def client():
    app = create_app(DatabaseSettings(host="127.0.0.1", port=1, app_password="unused"))

    @app.get("/probe")
    def probe(value: int):
        if value == 0:
            raise HTTPException(409, MARKER)
        if value == 1:
            raise SQLAlchemyError(MARKER)
        raise RuntimeError(MARKER)

    with TestClient(app) as c:
        yield c


def test_header_forwarded_or_generated(client):
    cid = str(uuid4())
    for value in [cid, MARKER, None]:
        response = client.get("/health/live", headers={"X-Correlation-Id": value} if value else {})
        actual = response.headers["x-correlation-id"]
        assert UUID(actual)
        assert (actual == value) == (value == cid)
    response = client.get("/health/live", headers=[("X-Correlation-Id", cid)] * 2)
    assert UUID(response.headers["x-correlation-id"]) != UUID(cid)


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/probe?value=" + MARKER, 422, "VALIDATION_FAILED"),
        ("/probe?value=0", 409, "HTTP_409"),
        ("/probe?value=1", 500, "INTERNAL_ERROR"),
        ("/probe?value=2", 500, "INTERNAL_ERROR"),
        ("/missing", 404, "HTTP_404"),
    ],
)
def test_safe_problem(client, caplog, path, status, code):
    cid = str(uuid4())
    response = client.get(path, headers={"X-Correlation-Id": cid})
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["x-correlation-id"] == cid
    assert MARKER not in response.text
    assert not any(
        MARKER in r.getMessage() for r in caplog.records if r.name.startswith("core_api")
    )

    problem = Problem.model_validate(response.json())
    assert (problem.code, problem.status, problem.correlation_id) == (code, status, UUID(cid))


def test_route_allow_header(client):
    response = client.post("/health/live")
    assert response.status_code == 405
    assert "GET" in response.headers["allow"]
    assert response.json()["correlation_id"] == response.headers["x-correlation-id"]
