import unittest
from dataclasses import replace
from datetime import timedelta

from fixtures.pizza_replay import NOW, replay, stages, ticket


class PizzaReplay(unittest.TestCase):
    def setUp(self):
        self.a, self.b = stages()[0][:2]
        self.edit = stages()[2][-2]

    def test_synthetic_remaining_quantity_drop_and_terminal_signal(self):
        # 합성 입력의 결과만 대조한다. D02 취소 허용 여부나 D03 재고 환산을 정하지 않는다.
        reports = [replay(rows) for rows in stages()]
        self.assertEqual(
            [r["확정"] for r in reports],
            [
                (2, 5, 12),
                (2, 5, 12),
                (2, 4, 12),
                (1, 1, 12),
                (0, 0, None),
            ],
        )
        for step, report in enumerate(reports, 1):
            b = next(row for row in report["근거"] if row["주문"] == str(self.b.aggregate_id))
            expected = ("미완료", "기록 없음") if step <= 3 else ("완료", "미확인")
            self.assertEqual((b["주방"], b["통지"]), expected, f"단계 {step}")

    def test_store_commit_and_clock(self):
        rows = [self.a, replace(self.a, store="other"), replace(self.b, committed=False)]
        self.assertEqual(replay(rows)["확정"], (1, 2, 12))
        self.assertEqual(replay([self.a, self.b], at=NOW - timedelta(minutes=6))["확정"], (1, 2, 6))
        self.assertEqual(replay(rows, at=NOW + timedelta(days=1))["확정"], (1, 2, 1452))

    def test_duplicates_and_rebuild(self):
        ledger = stages()[4]
        self.assertEqual(
            replay(list(reversed(ledger)) + [replace(self.a, id="copy")]), replay(ledger)
        )
        self.assertIsNone(replay([self.edit])["확정"])
        self.assertEqual(replay([self.edit, self.a])["확정"], (1, 1, 12))

    def test_conflict_survives_later_version_until_clean_rebuild(self):
        bad = replace(self.edit, id="bad", data=())
        ledger = [self.a, self.edit, stages()[4][-1]]
        self.assertIsNone(replay(ledger + [bad])["확정"])
        self.assertEqual(replay(ledger)["확정"], (0, 0, None))

    def test_demo_ticket_sequence_and_reference(self):
        """합성 재생에서 과거 주문을 참조한 완료는 재확인 대상으로 집계한다."""
        first = ticket(self.a, 1, 1)
        second = ticket(self.a, 2, 2)
        rows = [self.a, self.edit]
        self.assertIsNone(replay(rows + [second])["확정"])
        self.assertIsNone(replay([self.a, second, first])["확정"])
        self.assertEqual(replay(rows + [first])["근거"][0]["주방"], "재확인")
        self.assertEqual(replay(rows + [second, first])["확정"], (0, 0, None))
        self.assertIsNone(replay(rows + [first, replace(first, id="x", data=2)])["확정"])

    def test_unknown_and_option_dependent_lines_never_use_names(self):
        items = self.a.data["items"]
        items.extend(
            [
                dict(items[0], menu_item_id="missing"),
                dict(items[0], menu_item_id="variable", option_names=["두판"]),
            ]
        )
        r = replay([self.a])
        self.assertIsNone(r["확정"])
        self.assertEqual(r["확인판수"], 2)
        self.assertEqual(len(r["미분류"]), 2)

    def test_display_names_do_not_change_counts(self):
        line = self.a.data["items"][0]
        line.update(name="스파게티", option_names=["두판"])
        self.assertEqual(replay([self.a])["확정"], (1, 2, 12))

    def test_same_number_in_other_store_and_uncommitted_change(self):
        other = replace(self.a, store="other", recipe=())
        rows = [self.a, other, replace(self.edit, committed=False)]
        self.assertEqual(replay(rows), replay([self.a]))
        self.assertIsNone(replay(rows, store="other")["확정"])

    def test_demo_unsupported_remaining_quantities_hold_totals(self):
        """감소만 표현하는 합성 입력 범위 밖이면 집계만 보류한다."""
        for value in [(-1, 1), (3, 1), (True, 1), None, (1.5, 1)]:
            with self.subTest(value=value):
                self.assertIsNone(replay([self.a, replace(self.edit, data=value)])["확정"])

    def test_demo_holds_totals_for_changes_after_terminal_signal(self):
        """종료 후 변경을 해석하지 않는 합성 시나리오의 한계다."""
        late = replace(self.edit, id="late", aggregate_version=4, at=NOW)
        self.assertIsNone(replay(stages()[4] + [late])["확정"])

    def test_invalid_ticket_reference_holds_totals(self):
        self.assertIsNone(replay([self.a, ticket(self.a, 1, None)])["확정"])

    def test_clock_needs_timezone(self):
        with self.assertRaisesRegex(ValueError, "시간대"):
            replay([self.a], at=NOW.replace(tzinfo=None))

    def test_new_recipe_does_not_recalculate_accepted_lines(self):
        from unittest.mock import patch

        with patch("fixtures.pizza_replay.RECIPE", ()):
            new_order = stages()[0][0]
            self.assertNotEqual(new_order.recipe, self.a.recipe)
            self.assertIsNone(replay([new_order])["확정"])
            self.assertEqual(replay([self.a, self.edit])["확정"], (1, 1, 12))

    def test_cli_reports_invalid_times_without_traceback(self):
        import subprocess
        import sys
        from pathlib import Path

        script = Path(__file__).resolve().parents[1] / "fixtures/pizza_replay.py"
        for value in ("잘못된값", "2026-12-21T18:27:00"):
            with self.subTest(value=value):
                result = subprocess.run(
                    [sys.executable, str(script), value], capture_output=True, text=True
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertIn("2026-12-21T18:27:00+09:00", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_malformed_order_preserves_other_evidence(self):
        for bad in (
            replace(self.a, data={}),
            replace(self.a, data=dict(self.a.data, items=[{"quantity": 1}])),
            replace(self.edit, aggregate_version="2"),
        ):
            with self.subTest(event=bad.id):
                report = replay([self.b, bad, self.a] if bad.id == self.edit.id else [self.b, bad])
                self.assertIsNone(report["확정"])
                self.assertEqual(report["확인판수"], 3)
                self.assertEqual(report["근거"][0]["주문"], str(self.b.aggregate_id))

    def test_no_observed_order_does_not_confirm_zero(self):
        for report in (
            replay([]),
            replay([self.a], at=NOW - timedelta(minutes=13)),
            replay([self.a], store="other"),
            replay([replace(self.a, committed=False)]),
        ):
            self.assertIsNone(report["확정"])
            self.assertIn("원장 없음", report["이유"])

    def test_delayed_commit_is_invisible_until_commit_time(self):
        late = replace(self.a, committed_at=NOW + timedelta(minutes=1))
        self.assertEqual(replay([late, self.b])["확정"], (1, 3, 4))
        self.assertEqual(replay([late, self.b], at=late.committed_at)["확정"], (2, 5, 13))

    def test_unknown_signal_cannot_silently_skip_an_edit(self):
        report = replay([self.a, replace(self.edit, type="edt"), self.b])
        self.assertIsNone(report["확정"])
        self.assertIn("알 수 없는 신호", report["이유"][0])
        self.assertEqual(report["확인판수"], 3)

    def test_redelivery_times_do_not_change_order_or_ticket_identity(self):
        done = ticket(self.b, 1, 1)
        original = [self.a, self.b, done]
        for row in (self.a, done):
            for event_id in (row.id, "retry"):
                with self.subTest(signal=row.id, event_id=event_id):
                    retry = replace(row, id=event_id, at=NOW, committed_at=NOW)
                    self.assertEqual(replay([retry, *original]), replay(original))
                    self.assertEqual(replay([*original, retry]), replay(original))

    def test_invalid_signal_metadata_holds_totals_and_keeps_valid_orders(self):
        naive = NOW.replace(tzinfo=None)
        for field, value in [("at", naive), ("committed_at", naive), ("id", []), ("id", "")]:
            with self.subTest(field=field):
                bad = replace(self.a, **{field: value})
                report = replay([bad, self.b])
                self.assertIsNone(report["확정"])
                self.assertIn(field, " ".join(report["이유"]))
                self.assertEqual(report["확인판수"], 3)
                self.assertEqual(replay([replace(bad, store="other"), self.b]), replay([self.b]))

    def test_retimed_retry_with_changed_payload_is_still_a_conflict(self):
        changed = replace(self.a, at=NOW, data=dict(self.a.data, ordered_at=NOW.isoformat()))
        for event_id in (self.a.id, "copy"):
            with self.subTest(event_id=event_id):
                report = replay([self.a, replace(changed, id=event_id)])
                self.assertIsNone(report["확정"])
                self.assertIn("내용 충돌", " ".join(report["이유"]))

    def test_checkout_precedes_an_installed_fixtures_package(self):
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as site:
            external = Path(site, "fixtures")
            external.mkdir()
            (external / "__init__.py").write_text("", encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    "-c",
                    "import sys; sys.path[:0] = sys.argv[1:]; "
                    "from fixtures import pizza_replay; print(pizza_replay.__file__)",
                    str(root),
                    site,
                ],
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(result.stdout.strip()).resolve(), root / "fixtures/pizza_replay.py")
