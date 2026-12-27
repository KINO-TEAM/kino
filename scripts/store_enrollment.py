"""Offline POSIX operator utility. Read the owner PIN only from a non-echoing terminal."""

import json
import os
import re
import stat
import sys
import warnings
from datetime import UTC, datetime, timedelta
from getpass import GetPassWarning, getpass
from hashlib import scrypt
from pathlib import Path
from secrets import token_bytes, token_hex
from time import time_ns

from core_api.device_sessions import digest
from core_api.kitchen_channel import ChannelSettings
from core_api.store_profile import StoreProfile, load_profile


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def _write(folder, name, value):
    fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=folder)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        os.fchmod(fd, 0o600)
        stream.write(value + "\n")
        stream.flush()
        os.fsync(fd)


def _issue(source, output, previous=None):
    if os.name != "posix" or output.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError
    parent = output.parent.stat()
    if parent.st_uid != os.geteuid() or parent.st_mode & 0o077:
        raise PermissionError
    data = json.loads(source.read_bytes(), object_pairs_hook=_unique)
    if type(data) is not dict or {"pin_salt", "pin_hash"} & data.keys():
        raise ValueError
    devices = data["devices"]
    if type(devices) is not list or not 1 <= len(devices) <= 128:
        raise ValueError
    # Microsecond clock also avoids recycling early sequential IDs on a fresh installation.
    epoch = time_ns() // 1000
    if previous:
        prior = load_profile(str(previous))
        if str(prior.store) != data["store"]:
            raise ValueError
        epoch = max(epoch, 1 + max(d.epoch for d in prior.devices))
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        pin = getpass("점주 PIN 입력 ")
        if not re.fullmatch("[0-9]{6,12}", pin) or pin != getpass("점주 PIN 확인 "):
            raise ValueError
    salt = token_bytes(16)
    data["pin_salt"] = salt.hex()
    data["pin_hash"] = scrypt(pin.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024**2).hex()
    codes = []
    deadline = datetime.now(UTC) + timedelta(minutes=10)
    for i, item in enumerate(devices):
        if type(item) is not dict or set(item) != {"device", "user", "use"}:
            raise ValueError
        code = token_hex(32)
        codes.append(code)
        item.update(code_hash=digest(code), epoch=epoch + i, enroll_until=deadline)
    profile = StoreProfile.model_validate(data)
    ChannelSettings(profile.origin, 32, 32, 32, 5, 4)
    # An operator-controlled parent is required. Never reuse an existing directory.
    output.mkdir(mode=0o700)
    folder = os.open(output, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(folder)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise PermissionError
        for device, code in zip(profile.devices, codes, strict=True):
            _write(folder, f"{device.device}.code", code)
        _write(folder, ".pending", profile.model_dump_json())
        if datetime.now(UTC) >= deadline:
            raise ValueError
        # A hard link publishes the complete profile without replacing an existing file.
        os.link(
            ".pending", "profile.json", src_dir_fd=folder, dst_dir_fd=folder, follow_symlinks=False
        )
        os.unlink(".pending", dir_fd=folder)
    finally:
        os.close(folder)


def main(args):
    try:
        if len(args) not in (2, 3):
            raise ValueError
        _issue(*map(Path, args))
    except (Exception, KeyboardInterrupt):
        print(
            "발급 실패. 입력과 새 출력 경로를 확인하고 미완성 자료는 사용하지 마세요.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
