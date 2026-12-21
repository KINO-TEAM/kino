"""Compare the public v1 event with the demo without opening a database."""

import unittest
from datetime import datetime

from fixtures.pizza_replay import stages


class PizzaReplayContract(unittest.TestCase):
    def test_synthetic_outbox_matches_public_order_save(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from uuid import UUID

        from restaurant.orders import public
        from restaurant.orders.domain.snapshots import OptionSnapshot
        from restaurant.orders.repository import OrderRepository
        from restaurant.shared.money import Money

        a, b = stages()[0][:2]
        cases = [
            (
                a,
                101,
                1,
                "18:18",
                [(1, "R", 2, [("치즈", 2), ("올리브", 1)]), (2, "스파게티", 1, [])],
            ),
            (b, 102, 2, "18:26", [(3, "두판세트", 1, []), (4, "반반", 1, [])]),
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
                fulfillment_type="takeout",
                total_amount=Money(30000),
            )
            items = [
                SimpleNamespace(
                    menu_item_id=UUID(int=menu),
                    name=name,
                    quantity=count,
                    options=tuple(
                        OptionSnapshot(
                            option_group_id=UUID(int=601),
                            option_group_name="토핑",
                            price_rule="sum",
                            option_id=UUID(int=option_id),
                            name=label,
                            price_delta=Money.won(0),
                            quantity=qty,
                        )
                        for option_id, (label, qty) in enumerate(options, start=701)
                    ),
                )
                for menu, name, count, options in lines
            ]
            ctx = SimpleNamespace(session=None, store_id=UUID(int=501))
            with patch.object(OrderRepository, "save", autospec=True, return_value=row):
                (event,) = public.save(ctx, SimpleNamespace(items=items)).events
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
