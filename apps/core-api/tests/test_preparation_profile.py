"""Preparation estimates are optional, menu-scoped trusted host settings."""

from uuid import uuid4

import pytest
from core_api.store_profile import StoreProfile
from pydantic import ValidationError


def profile(*recipes):
    return StoreProfile(
        store=uuid4(),
        worker=uuid4(),
        origin="https://store.invalid",
        pin_salt="0" * 32,
        pin_hash="0" * 128,
        devices=[
            dict(
                device=uuid4(),
                user=uuid4(),
                epoch=1,
                use="pos",
                code_hash="0" * 64,
                enroll_until="2027-02-10T05:00:00Z",
            )
        ],
        stock=[dict(name="도우", unit="g", quantity=900)],
        recipes=recipes,
    )


@pytest.fixture
def recipe():
    return dict(
        item=uuid4(),
        variant="L",
        version=1,
        pizza=True,
        ingredients=[dict(name="도우", unit="g", quantity=415)],
    )


def test_host_configures_time_by_menu_across_options(recipe):
    assert profile(recipe).mapping().preparation_minutes is None
    timed = dict(recipe, preparation_minutes=12)
    option = dict(timed, variant="XL", options=[dict(id=uuid4(), quantity=1)])
    another = dict(recipe, item=uuid4())
    mapping = profile(timed, option, another).mapping()
    assert mapping.preparation_minutes == {recipe["item"]: 12}
    for minutes in (None, 15):
        with pytest.raises(ValidationError):
            profile(timed, dict(option, preparation_minutes=minutes))


@pytest.mark.parametrize("invalid", [True, 0, -1, 1.5, 10081, "12"])
def test_only_positive_whole_minutes_in_reservation_window(recipe, invalid):
    with pytest.raises(ValidationError):
        profile(dict(recipe, preparation_minutes=invalid))
