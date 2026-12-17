from datetime import UTC, datetime, timedelta
from uuid import RFC_4122

from restaurant.shared.ids import new_id

AT = datetime(2026, 12, 16, 4, 5, 6, 789000, tzinfo=UTC)


def test_new_id_is_rfc_uuid_version_7():
    value = new_id()
    assert value.version == 7
    assert value.variant == RFC_4122


def test_new_id_starts_with_unix_milliseconds_of_the_clock():
    expected = (AT - datetime(1970, 1, 1, tzinfo=UTC)) // timedelta(milliseconds=1)
    assert new_id(clock=lambda: AT).int >> 80 == expected


def test_later_millisecond_sorts_after_earlier_one():
    later = AT + timedelta(milliseconds=1)
    assert all(new_id(clock=lambda: AT) < new_id(clock=lambda: later) for _ in range(200))


def test_ids_in_the_same_millisecond_are_unique():
    assert len({new_id(clock=lambda: AT) for _ in range(10_000)}) == 10_000
