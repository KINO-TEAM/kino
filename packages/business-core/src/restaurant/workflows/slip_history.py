"""Ledger view of issuance attempts, independent of physical device activity."""

from collections import Counter
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from restaurant.workflows.slips import Slip

SlipAction = Literal["original", "correction", "reprint"]


@dataclass(frozen=True)
class SlipEntry:
    slip: Slip
    action: SlipAction
    attempt: int
    original_id: UUID | None


def entries(rows: tuple[Slip, ...]) -> tuple[SlipEntry, ...]:
    """Keep issuance order and the direct snapshot reference on each stored slip."""
    counts: Counter[str] = Counter()
    roots: dict[tuple[str, UUID], UUID] = {}
    result = []
    for row in rows:
        kind = row.content.kind
        counts[kind] += 1
        action: SlipAction
        root: UUID | None
        if row.original is None:
            action = "original"
            root = row.id
        else:
            action = "correction" if row.correction_version is not None else "reprint"
            root = roots.get((kind, row.original))
        if root is not None and action != "reprint":
            roots[kind, row.id] = root
        result.append(SlipEntry(row, action, counts[kind], root))
    return tuple(result)
