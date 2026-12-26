from dataclasses import replace
from uuid import UUID

import pytest

from fixtures.parallel_observation import Row, compare, rehearse


def test_group_drift_is_a_missing_and_an_extra_not_a_match():
    row = Row(UUID(int=1), "pos", "v1", UUID(int=3), 7000)
    changes = [
        replace(row, store=UUID(int=2)),
        replace(row, channel="baemin"),
        replace(row, version="v2"),
    ]
    results = compare((row,), tuple(changes))
    assert len(results) == 4
    assert [g["missing"] for g in results if g["missing"]] == [[str(row.order)]]
    assert sum(bool(group["extra"]) for group in results) == 3
    assert sorted(group["delta"] for group in results) == [-7000, 7000, 7000, 7000]


def test_conflicting_duplicate_preserves_both_observations():
    row = Row(UUID(int=1), "pos", "v1", UUID(int=3), 7000)
    observations = (replace(row, total=9000), row)
    (group,) = compare((row,), observations)
    assert group["duplicates"] == [str(row.order)]
    assert group["price_changes"] == [str(row.order)]
    assert group["delta"] == 9000
    assert observations[0].total == 9000
    with pytest.raises(ValueError):
        compare((row, row), ())


def test_separate_replay_does_not_erase_the_initial_gap_or_count_field_days():
    result = rehearse()
    assert result["synthetic"] is True
    assert result["real_orders"] == result["observed_days"] == 0
    groups = result["observed"]
    assert len(groups) == 6
    assert {g["channel"] for g in groups} == {"pos", "baemin", "yogiyo", "coupang_eats", "ddangyo"}
    assert len({g["store"] for g in groups}) == 2
    assert {g["version"] for g in groups} == {"v1", "v2"}
    (pos,) = [g for g in groups if g["version"] == "v2"]
    assert pos["reordered"] and pos["duplicates"] and pos["missing"]
    assert pos["delta"] == 0 and not pos["matched"]
    assert any(g["delta"] == -20000 for g in groups)
    assert len(result["replayed"]) == len(groups)
    assert all(g["matched"] for g in result["replayed"])
