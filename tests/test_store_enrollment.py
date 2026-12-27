"""Offline enrollment uses synthetic store data only."""

import json
import stat
from datetime import UTC, datetime, timedelta
from hashlib import scrypt
from secrets import randbelow
from uuid import uuid4

import pytest
from core_api.store_profile import load_profile
from restaurant.workflows.device_sessions import digest

from scripts import store_enrollment as cli


@pytest.fixture
def template(tmp_path, monkeypatch):
    src = tmp_path / "source.json"
    src.write_text(
        json.dumps(
            dict(
                store=str(uuid4()),
                worker=str(uuid4()),
                origin="https://test.invalid",
                devices=[
                    dict(device=str(uuid4()), user=str(uuid4()), use=role)
                    for role in ("pos", "kitchen")
                ],
                stock=[dict(name="dough", unit="g", quantity=850)],
                recipes=[
                    dict(
                        item=str(uuid4()),
                        pizza=True,
                        variant="L",
                        version=1,
                        ingredients=[dict(name="dough", unit="g", quantity=415)],
                    )
                ],
            )
        )
    )
    pin = str(randbelow(900000) + 100000)
    monkeypatch.setattr(cli, "getpass", lambda _: pin)
    return src, tmp_path / "bundle", pin


def test_devices_use_distinct_one_time_secrets(template, capsys):
    src, out, pin = template
    before = datetime.now(UTC)
    assert cli.main([src, out]) == 0
    profile = load_profile(str(out / "profile.json"))
    assert stat.S_IMODE(out.stat().st_mode) == 0o700
    assert len({d.epoch for d in profile.devices}) == 2
    assert (
        scrypt(
            pin.encode(),
            salt=bytes.fromhex(profile.pin_salt),
            n=2**15,
            r=8,
            p=1,
            maxmem=64 * 1024**2,
        ).hex()
        == profile.pin_hash
    )
    for d in profile.devices:
        path = out / f"{d.device}.code"
        code = path.read_text().strip()
        assert len(bytes.fromhex(code)) == 32 and digest(code) == d.code_hash
        assert before < d.enroll_until <= datetime.now(UTC) + timedelta(minutes=10)
        assert code not in (out / "profile.json").read_text()
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE((out / "profile.json").stat().st_mode) == 0o600
    assert capsys.readouterr() == ("", "")
    assert cli.main([src, out]) != 0
    assert load_profile(str(out / "profile.json")) == profile


def test_rotation_and_denied_old_profile_mismatch(template):
    src, out, _ = template
    assert cli.main([src, out]) == 0
    prior = out / "profile.json"
    another = out.with_name("another")
    assert cli.main([src, another, prior]) == 0
    old, new = load_profile(str(prior)), load_profile(str(another / "profile.json"))
    assert max(d.epoch for d in old.devices) < min(d.epoch for d in new.devices)
    assert new.pin_salt != old.pin_salt and new.pin_hash != old.pin_hash
    src.write_text(src.read_text().replace(str(old.store), str(uuid4())))
    assert cli.main([src, out.with_name("wrong"), prior]) != 0


def test_failures_never_echo_secrets(template, monkeypatch, capsys):
    src, out, pin = template
    values = iter([pin, "wrong"])
    monkeypatch.setattr(cli, "getpass", lambda _: next(values))
    assert cli.main([src, out]) != 0
    assert not out.exists()
    monkeypatch.setattr(cli, "getpass", lambda _: pin)
    src.write_text('{"pin":"' + pin + '","pin":"bad"}')
    assert cli.main([src, out]) != 0
    assert not out.exists()
    stdout, stderr = capsys.readouterr()
    assert not stdout and pin not in stderr


def test_symlink_cannot_target_existing_directory(template, tmp_path):
    src, out, _ = template
    target = tmp_path / "existing"
    target.mkdir()
    out.symlink_to(target)
    assert cli.main([src, out]) != 0
    assert not list(target.iterdir())


def test_expired_bundle_never_publishes_profile(template, monkeypatch):
    src, out, _ = template
    times = iter([datetime.now(UTC), datetime.now(UTC) + timedelta(hours=1)])

    class Clock:
        @staticmethod
        def now(zone):
            return next(times)

    monkeypatch.setattr(cli, "datetime", Clock)
    assert cli.main([src, out]) != 0
    assert not (out / "profile.json").exists()


def test_without_secure_terminal_refuses_to_read_pin(template, monkeypatch):
    src, out, _ = template

    def echoing(_):
        cli.warnings.warn("unsafe", cli.GetPassWarning, stacklevel=2)
        pytest.fail("continued to read insecure input")

    monkeypatch.setattr(cli, "getpass", echoing)
    assert cli.main([src, out]) != 0
    assert not out.exists()


def test_output_parent_must_be_private(template, tmp_path):
    src, out, _ = template
    tmp_path.chmod(0o755)
    try:
        assert cli.main([src, out]) != 0
        assert not out.exists()
    finally:
        tmp_path.chmod(0o700)
