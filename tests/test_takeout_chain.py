import json
from pathlib import Path
from uuid import UUID

import pytest

from fixtures.takeout import replay

sample = json.loads(Path("fixtures/takeout.json").read_text())


def test_identity_and_recovery():
    with pytest.raises(PermissionError):
        replay(sample, UUID(int=2))
    result = replay(sample, UUID(sample["store"]))
    assert set(result["orders"]) == {UUID(sample["order"])}
    assert result["number"] == sample["number"]
    assert result["totals"] == [sample["expected"]] * 4
    assert result["copies"] == result["printed"] == 1
    assert result["status"] == "printed"
    assert result["delta"] == 0
    assert result["stockHistory"] == [
        ("accept", 2, 0),
        ("start", 2, 0),
        ("insert", 2, 0),
        ("extend", 2, 0),
        ("staff", 0, 2),
    ]
    assert result["reserved"] == 0 and result["consumed"] == 2
    assert result["collectionVersion"] == 3
    assert result["actual"] == 420


def test_expected_amount_is_not_the_calculation():
    altered = {**sample, "expected": 1}
    with pytest.raises(ValueError, match="amount"):
        replay(altered, UUID(sample["store"]))
