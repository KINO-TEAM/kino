import unittest
from dataclasses import replace
from datetime import datetime, timedelta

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

    def test_independent_ticket_sequence_and_reference(self):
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

    def test_synthetic_outbox_matches_public_order_save(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from uuid import UUID

        from restaurant.orders import public
        from restaurant.shared.money import Money

        cases = [
            (self.a, 101, 1, "18:18", [(1, "R", 2), (2, "스파게티", 1)]),
            (self.b, 102, 2, "18:26", [(3, "두판세트", 1), (4, "반반", 1)]),
        ]
        for signal, key, number, clock, lines in cases:
            ordered = datetime.fromisoformat(f"2026-12-21T{clock}:00+09:00")
            row = SimpleNamespace(
                id=UUID(int=key),
                version=1,
                order_no=number,
                ordered_at=ordered,
                business_date=ordered.date(),
                status="accepted",
                channel="pos",
                total_amount=Money(30000),
            )
            items = [
                SimpleNamespace(
                    menu_item_id=UUID(int=menu),
                    name=name,
                    quantity=count,
                    options=(),
                )
                for menu, name, count in lines
            ]
            with patch.object(public, "OrderRepository") as repo:
                repo.return_value.save.return_value = row
                (event,) = public.save(object(), SimpleNamespace(items=items)).events
            self.assertEqual(
                signal.outbox(),
                {
                    "type": event.type,
                    "schema_version": event.schema_version,
                    "aggregate_id": event.aggregate_id,
                    "aggregate_version": event.aggregate_version,
                    "payload": event.payload,
                },
            )

    def test_display_names_do_not_change_counts(self):
        line = self.a.data["items"][0]
        line.update(name="스파게티", option_names=["두판"])
        self.assertEqual(replay([self.a])["확정"], (1, 2, 12))

    def test_same_number_in_other_store_and_uncommitted_change(self):
        other = replace(self.a, store="other", recipe=())
        rows = [self.a, other, replace(self.edit, committed=False)]
        self.assertEqual(replay(rows), replay([self.a]))
        self.assertIsNone(replay(rows, store="other")["확정"])

    def test_invalid_remaining_quantities_hold_totals(self):
        for value in [(-1, 1), (3, 1), (True, 1), None, (1.5, 1)]:
            with self.subTest(value=value):
                self.assertIsNone(replay([self.a, replace(self.edit, data=value)])["확정"])

    def test_cancelled_order_cannot_reopen_in_demo(self):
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
