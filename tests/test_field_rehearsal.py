"""FIELD-01: scripted inputs, not POS timings or release criteria."""

import os
import socket
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from fixtures.field_rehearsal import CASES, Drill, Timing


def test_matching_pair_reports_deltas_without_switching():
    trial = Drill()
    pair = CASES["match"]
    result = trial.compare(pair)
    assert result.reasons == ()
    assert result.delta == Timing(-4, -2, -1)
    assert trial.state == "comparison"
    assert trial.log == (result,)
    assert result.reference == result.shadow


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("duplicate", "duplicate"),
        ("amount", "amount"),
        ("lost", "missing"),
        ("extra", "extra"),
        ("unconfirmed", "unknown"),
        ("wrong-option", "content"),
        ("wrong-key", "identity"),
    ],
)
def test_difference_requires_explicit_fallback_and_preserves_evidence(name, reason):
    trial = Drill()
    result = trial.compare(CASES[name])
    assert reason in result.reasons and result.delta is None
    assert trial.state == "hold"
    with pytest.raises(RuntimeError):
        trial.compare(CASES["match"])
    with pytest.raises(ValueError):
        trial.return_to_legacy(checked=False)
    assert trial.state == "hold"
    trial.return_to_legacy(checked=True)
    assert trial.state == "legacy-only"
    assert trial.log == (result,)
    with pytest.raises(RuntimeError):
        trial.compare(CASES["match"])
    assert trial.log[0].shadow == CASES[name].shadow


def test_equal_totals_cannot_hide_two_incorrect_prices_or_a_duplicate_reference():
    pair = CASES["match"]
    one = pair.reference[0]
    two = replace(one, key="S-02", won=20000)
    changed = (replace(one, won=one.won + 1), replace(two, won=two.won - 1))
    assert "amount" in Drill().compare(replace(pair, reference=(one, two), shadow=changed)).reasons
    assert "duplicate" in Drill().compare(replace(pair, reference=(one, one))).reasons


def test_no_samples_never_counts_as_a_match():
    pair = replace(CASES["match"], reference=(), shadow=())
    trial = Drill()
    assert trial.compare(pair).reasons and trial.state == "hold"


def test_representative_io_guards_and_environment_snapshot(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("unexpected external effect")

    # Local test guards, no real settings are loaded.
    for obj, attr in (
        (socket, "socket"),
        (subprocess, "Popen"),
        (os, "system"),
        (Path, "write_text"),
        (Path, "write_bytes"),
        (os, "open"),
        (Path, "open"),
    ):
        monkeypatch.setattr(obj, attr, unexpected)
    monkeypatch.setattr("builtins.open", unexpected)
    env = dict(os.environ)
    trial = Drill()
    trial.compare(CASES["match"])
    trial.compare(CASES["duplicate"])
    trial.return_to_legacy(checked=True)
    assert dict(os.environ) == env
    assert trial.state == "legacy-only" and len(trial.log) == 2


def test_return_requires_a_hold_and_explicit_confirmation():
    trial = Drill()
    with pytest.raises(RuntimeError):
        trial.return_to_legacy(checked=True)
    trial.compare(CASES["lost"])
    with pytest.raises(ValueError):
        trial.return_to_legacy(checked=1)
    assert trial.state == "hold"


@pytest.mark.parametrize("bad", [Timing(-1, 2, 1), Timing(5, 2, 3), Timing(True, 2, 1)])
def test_incomplete_measurement_is_excluded_from_performance_comparison(bad):
    pair = replace(CASES["match"], kino=bad)
    trial = Drill()
    result = trial.compare(pair)
    assert result.reasons == ("measurement",) and result.delta is None
    assert trial.state == "comparison"
    assert trial.compare(CASES["match"]).delta is not None
    assert trial.excluded_count == 1


def test_invalid_measurement_never_suppresses_an_order_discrepancy():
    trial = Drill()
    result = trial.compare(replace(CASES["amount"], legacy=Timing(-1, 2, 1)))
    assert result.reasons == ("amount", "measurement")
    assert result.delta is None and trial.state == "hold"
    assert trial.excluded_count == 0


def test_same_amount_and_key_do_not_hide_wrong_store_or_day():
    pair = CASES["match"]
    original = pair.reference[0]
    for changed in (replace(original, store="B"), replace(original, day="2026-01-03")):
        assert "identity" in Drill().compare(replace(pair, shadow=(changed,))).reasons


def test_hold_retains_raw_measurements_for_diagnosis_and_never_counts_as_speedup():
    trial = Drill()
    pair = CASES["amount"]
    trial.compare(pair)
    trial.return_to_legacy(checked=True)
    assert trial.log[0].measurements == (pair.legacy, pair.kino)
    assert trial.log[0].delta is None
