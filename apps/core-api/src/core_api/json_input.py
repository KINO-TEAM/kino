"""Decode configuration and device requests without overwriting repeated keys."""

import json


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError
    return row


def load_unique_json(data: bytes | bytearray) -> object:
    return json.loads(data, object_pairs_hook=_unique_object)
