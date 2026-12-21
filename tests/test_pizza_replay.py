import unittest
from dataclasses import replace
from datetime import timedelta

from fixtures.pizza_replay import NOW, replay, stages, ticket


class PizzaReplay(unittest.TestCase):
    def setUp(self):
        self.a, self.b = stages()[0][:2]
        self.edit = stages()[2][-2]

    def test_five_steps_with_synthetic_recipe_and_remaining_counts(self):
        # 합성 입력의 결과만 대조한다. D02 취소 허용 여부나 D03 재고 환산을 정하지 않는다.
        reports = [replay(rows) for rows in stages()]
        assert [r["확정"] for r in reports] == [
            (2, 5, 12),
            (2, 5, 12),
            (2, 4, 12),
            (1, 1, 12),
            (0, 0, None),
        ]
        for report in reports[3:]:
            b = next(row for row in report["근거"] if row["주문"] == str(self.b.aggregate_id))
            assert (b["주방"], b["통지"]) == ("완료", "미확인")

    def test_store_commit_and_clock(self):
        rows = [self.a, replace(self.a, store="other"), replace(self.b, committed=False)]
        assert replay(rows)["확정"] == (1, 2, 12)
        assert replay([self.a, self.b], at=NOW - timedelta(minutes=6))["확정"] == (1, 2, 6)
        assert replay(rows, at=NOW + timedelta(days=1))["확정"] == (1, 2, 1452)

    def test_duplicates_and_rebuild(self):
        ledger = stages()[4]
        assert replay(list(reversed(ledger)) + [replace(self.a, id="copy")]) == replay(ledger)
        assert replay([self.edit])["확정"] is None
        assert replay([self.edit, self.a])["확정"] == (1, 1, 12)

    def test_conflict_survives_later_version_until_clean_rebuild(self):
        bad = replace(self.edit, id="bad", data=())
        ledger = [self.a, self.edit, stages()[4][-1]]
        assert replay(ledger + [bad])["확정"] is None
        assert replay(ledger)["확정"] == (0, 0, None)

    def test_independent_ticket_sequence_and_reference(self):
        first = ticket(self.a, 1, 1)
        second = ticket(self.a, 2, 2)
        rows = [self.a, self.edit]
        assert replay(rows + [second])["확정"] is None
        assert replay([self.a, second, first])["확정"] is None
        assert replay(rows + [first])["근거"][0]["주방"] == "재확인"
        assert replay(rows + [second, first])["확정"] == (0, 0, None)
        assert replay(rows + [first, replace(first, id="x", data=2)])["확정"] is None

    def test_unknown_and_option_dependent_lines_never_use_names(self):
        items = self.a.data["items"]
        items.extend(
            [
                dict(items[0], menu_item_id="missing"),
                dict(items[0], menu_item_id="variable", option_names=["두판"]),
            ]
        )
        r = replay([self.a])
        assert r["확정"] is None
        assert r["확인판수"] == 2 and len(r["미분류"]) == 2

    def test_placed_v1_keeps_recipe_outside_payload(self):
        event = self.a.outbox()
        assert (event["type"], event["schema_version"]) == ("orders.order.placed", 1)
        assert set(event["payload"]) == set(
            "order_no status channel ordered_at business_date "
            "total order_id fulfillment_type items".split()
        )
        line = self.a.data["items"][0]
        assert set(line) == {"menu_item_id", "name", "quantity", "option_names"}
        line.update(name="스파게티", option_names=["두판"])
        assert replay([self.a])["확정"] == (1, 2, 12)

    def test_same_number_in_other_store_and_uncommitted_change(self):
        other = replace(self.a, store="other", recipe=())
        rows = [self.a, other, replace(self.edit, committed=False)]
        assert replay(rows) == replay([self.a])
        assert replay(rows, store="other")["확정"] is None

    def test_invalid_remaining_quantities_hold_totals(self):
        for value in [(-1, 1), (3, 1), (True, 1), None, (1.5, 1)]:
            with self.subTest(value=value):
                assert replay([self.a, replace(self.edit, data=value)])["확정"] is None

    def test_cancelled_order_cannot_reopen_in_demo(self):
        late = replace(self.edit, id="late", aggregate_version=4, at=NOW)
        assert replay(stages()[4] + [late])["확정"] is None

    def test_invalid_ticket_reference_holds_totals(self):
        assert replay([self.a, ticket(self.a, 1, None)])["확정"] is None

    def test_clock_needs_timezone(self):
        with self.assertRaisesRegex(ValueError, "시간대"):
            replay([self.a], at=NOW.replace(tzinfo=None))

    def test_new_recipe_does_not_recalculate_accepted_lines(self):
        from unittest.mock import patch

        with patch("fixtures.pizza_replay.RECIPE", ()):
            assert replay([self.a, self.edit])["확정"] == (1, 1, 12)
