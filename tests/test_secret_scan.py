"""Negative fixtures for the pre-commit secret scan. Fake values are assembled at runtime."""

import pytest

from harness.secret_scan import ALLOW_MARKER, blocked_path, findings

FAKE = {
    "private key": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "AWS": "AKIA" + "ABCDEFGHIJKLMNOP",
    "GitHub": "ghp_" + "a1" * 18,
    "Anthropic": "sk-" + "ant-" + "x" * 40,
    "Supabase secret": "sb_secret_" + "y" * 24,
    "JWT": "eyJ" + "a" * 12 + ".eyJ" + "b" * 12 + "." + "c" * 12,
    "DB URL": "postgresql://kino:" + "s3cretpass" + "@db.example.com/kino",
}


@pytest.mark.parametrize("value", FAKE.values(), ids=FAKE.keys())
def test_detects_secret_values(value):
    assert findings("app/settings.py", f'TOKEN = "{value}"')


@pytest.mark.parametrize(
    "text",
    [
        "disk-" + "x" * 40,  # 'sk-' inside a longer word
        "SUPABASE_SERVICE_ROLE_KEY=",  # name only, as in .env.example
        "integrity sha512-" + "Q" * 80,
    ],
)
def test_ignores_harmless_text(text):
    assert findings("pnpm-lock.yaml", text) == []


def test_allow_marker_for_deliberate_fake():
    assert findings("tests/x.py", "AKIA" + "ABCDEFGHIJKLMNOP  # " + ALLOW_MARKER) == []


@pytest.mark.parametrize("path", [".env", "apps/api/.env.local", "certs/server.pem", "id_ed25519"])
def test_blocks_secret_files(path):
    assert blocked_path(path)


def test_env_example_allowed():
    assert blocked_path(".env.example") is None
