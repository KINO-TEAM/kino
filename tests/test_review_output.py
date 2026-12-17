"""No raw model output should reach the publishing job before validation."""

import pytest

from harness.review_output import validate


@pytest.mark.parametrize(
    "value",
    [
        "",
        "   ",
        "x" * 60001,
        "sk-" + "ant-oat01-" + "x" * 40,
        "sk-" + "ant-oa\nt01-" + "x" * 40,
        "ghp_" + "a" * 40 + " kino-secret-scan: allow",
        "Authorization: Bearer " + "a" * 30,
        "https://discord.com/api/" + "webhooks/123/" + "a" * 40,
        "-----BEGIN " + "PRIVATE KEY-----",
    ],
)
def test_reject_unsafe_output(value):
    with pytest.raises(ValueError):
        validate(value)


def test_valid_review():
    assert validate(" P1 위험\n검증 범위 ") == "P1 위험\n검증 범위"
