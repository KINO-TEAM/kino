"""SIM-33 compare two synthetic streams without writing either one."""

import json
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import UUID

from fixtures import channel_replay, takeout


@dataclass(frozen=True)
class Row:
    store: UUID
    channel: str
    version: str
    order: UUID
    total: int


def _group(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row.store, row.channel, row.version].append(row)
    return groups


def compare(reference, observations):
    expected, actual = _group(reference), _group(observations)
    results = []
    for scope in sorted(expected.keys() | actual.keys()):
        store, channel, version = scope
        baseline = {row.order: row.total for row in expected[scope]}
        if len(baseline) != len(expected[scope]):
            raise ValueError("ambiguous reference")
        seen = defaultdict(list)
        for row in actual[scope]:
            seen[row.order].append(row.total)
        common = [key for key in baseline if key in seen]
        reordered = common != [key for key in seen if key in baseline]
        duplicates = [str(key) for key, values in seen.items() if len(values) > 1]
        missing = [str(key) for key in baseline if key not in seen]
        extra = [str(key) for key in seen if key not in baseline]
        changes = [str(key) for key in common if any(v != baseline[key] for v in seen[key])]
        results.append(
            dict(
                store=str(store),
                channel=channel,
                version=version,
                expected=len(baseline),
                observed=len(actual[scope]),
                delta=sum(row.total for row in actual[scope]) - sum(baseline.values()),
                missing=missing,
                extra=extra,
                duplicates=duplicates,
                price_changes=changes,
                reordered=reordered,
                matched=not (reordered or duplicates or missing or extra or changes),
            )
        )
    return results


def _observe(sample, orders):
    for row in orders:
        if row.channel == "pos":
            result = takeout.replay(dict(sample, order=str(row.order)), row.store)
            yield replace(row, order=result["orders"][0], total=result["totals"][0])
        else:
            receipt = channel_replay.rehearse(
                row.channel,
                channel_replay.CASES[row.channel],
                signal="accepted",
                supported=True,
                outcome="confirmed",
            )
            if receipt.accepted and receipt.detail:
                yield replace(row, order=receipt.accepted, total=receipt.detail.total)


def rehearse():
    sample = json.loads(Path(__file__).with_name("takeout.json").read_text())
    first = Row(UUID(sample["store"]), "pos", "v1", UUID(sample["order"]), sample["expected"])
    pos = [replace(first, version="v2", order=UUID(int=first.order.int + i)) for i in range(3)]
    channels = [
        Row(channel_replay.STORE, name, "v1", case.order, case.total)
        for name, case in channel_replay.CASES.items()
    ]
    reference = [first, *pos, *channels]
    disrupted = [
        first,
        pos[2],
        pos[2],
        pos[0],
        *(row for row in channels if row.channel != "baemin"),
    ]
    return dict(
        synthetic=True,
        real_orders=0,
        observed_days=0,
        observed=compare(reference, _observe(sample, disrupted)),
        replayed=compare(reference, _observe(sample, reference)),
    )


if __name__ == "__main__":
    print(json.dumps(rehearse(), ensure_ascii=False, indent=2))
