"""SIM-34 read-only fake Host. Manual drills do not depend on its availability."""

import json
from datetime import date, datetime
from pathlib import Path
from uuid import UUID

from kino_contracts.six import Evidence, Reference, compare_reference
from restaurant.shared.money import Money


def _read(name):
    data = json.loads((Path(__file__).parent / "mvp" / name).read_text(encoding="utf-8"))
    if data["synthetic"] is not True:
        raise ValueError("synthetic data required")
    return data


SHIFT, OPS = _read("shift.json"), _read("operations.json")
DAY = date.fromisoformat(SHIFT["business_date"])
NOW = datetime.fromisoformat(SHIFT["as_of"])
STORE = UUID(SHIFT["store_id"])
_ROWS = _read("six.json")["cases"]
CASES = {
    row["reference"]["target"]["kind"]: Reference.model_validate(row["reference"]) for row in _ROWS
}


def shift_catalog():
    seed = json.loads(
        (Path(__file__).parent / "seed/pizzanews-menu.json").read_text(encoding="utf-8")
    )
    groups = {g["id"]: g for g in seed["option_groups"]}
    return {
        UUID(m["id"]): {
            **m,
            "price": Money.from_contract(m["price"]),
            "groups": [groups[key] for key in m["option_group_ids"]],
        }
        for m in seed["menu_items"]
    }


class FakeHost:
    def __init__(self, sources=None):
        if sources is None:
            sources = [Evidence.model_validate(row["evidence"]) for row in _ROWS]
        self.sources = {}
        for source in sources:
            if source.current is None or source.current.target.kind in self.sources:
                raise ValueError("missing or repeated evidence")
            self.sources[source.current.target.kind] = source
        if self.sources.keys() != CASES.keys():
            raise ValueError("missing evidence")

    def stop(self):
        self.sources.clear()

    def check(self, reference):
        observed = self.sources.get(reference.target.kind, Evidence(source="unavailable"))
        return compare_reference(reference, observed, authenticated_store=STORE)
