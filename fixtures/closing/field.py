"""Synthetic DISC-01 to CLOSE-02 handoff. No real data source is accepted."""

import csv
from datetime import datetime, time
from pathlib import Path
from uuid import UUID

from kino_contracts.closing import ClosingRequest
from restaurant.operations.public import compare_closing

from fixtures.closing.discovery import SEOUL, Order, assess

STORE = UUID("00000000-0000-4000-8000-00000000d001")


def missing_checks():
    counts = {}
    for name in ("pos-ledger", "independent-source"):
        with Path(__file__).with_name(name + ".csv").open(encoding="utf-8", newline="") as source:
            counts[name] = sum(
                not (row["확인 결과"].strip() and row["근거"].strip())
                for row in csv.DictReader(source)
            )
    return counts


def pairs():
    def order(source, key, total):
        return Order(
            source,
            key,
            total,
            STORE,
            "baemin",
            datetime(2026, 12, 21, 20, tzinfo=SEOUL),
            independent=True,
            permitted=True,
            requires_reentry=False,
            cutoff=time(3),
            basis="order_total_krw",
            discounts="after_store_discount",
            cancellations="partial_on_order_day",
        )

    return [
        (order("synthetic-pos", key, a), order("synthetic-channel", key, b))
        for key, a, b in [("synthetic-S01", 24900, 25300), ("synthetic-S02", 25300, 24900)]
    ]


def checked_request(sample):
    # Only these two synthetic pairs may enter the drill. Never turn checklists into approval.
    if len(sample) != 2 or any(assess(a, b).scope != "order" for a, b in sample):
        return None
    if {a.verified_key for a, _ in sample} != {"synthetic-S01", "synthetic-S02"}:
        return None
    first_order = sample[0][0]
    if any(
        a.store != STORE
        or (a.channel, a.business_day(), a.cutoff, a.discounts, a.cancellations)
        != (
            first_order.channel,
            first_order.business_day(),
            first_order.cutoff,
            first_order.discounts,
            first_order.cancellations,
        )
        for pair in sample
        for a in pair
    ):
        return None

    def sheet(side):
        first = sample[0][side]
        return dict(
            source=first.source,
            store_id=first.store,
            business_date=first.business_day().isoformat(),
            cutoff=first.cutoff.strftime("%H:%M"),
            channel=first.channel,
            currency="KRW",
            basis="order_total",
            discounts=first.discounts,
            cancellations=first.cancellations,
            row_unit="order",
            rows=[
                dict(local_id=i, common_key=pair[side].verified_key, total=pair[side].total)
                for i, pair in enumerate(sample, 1)
            ],
        )

    return ClosingRequest.model_validate({"base": sheet(0), "other": sheet(1)})


def compare(sample):
    request = checked_request(sample)
    if request is None:
        return None
    return compare_closing(request, STORE).root
