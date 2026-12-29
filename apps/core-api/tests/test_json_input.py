import pytest
from core_api.json_input import load_unique_json


@pytest.mark.parametrize("raw", [b'{"a":1,"a":2}', bytearray(b'{"x":[{"a":1,"a":1}]}')])
def test_reject_duplicate_keys_at_any_depth(raw):
    with pytest.raises(ValueError):
        load_unique_json(raw)


def test_keys_can_repeat_in_different_objects():
    assert load_unique_json(b'[{"a":1},{"a":2}]') == [{"a": 1}, {"a": 2}]
