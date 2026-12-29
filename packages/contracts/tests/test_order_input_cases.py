"""Same order inputs as the practice POS. No catalogue or database required."""

import json
from pathlib import Path

import pytest
from kino_contracts.orders import OrderCreateRequest
from pydantic import ValidationError

INPUTS = json.loads(
    (Path(__file__).parents[3] / "fixtures" / "order-input-cases.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", INPUTS["cases"], ids=lambda case: case["name"])
def test_order_input(case):
    request = {**INPUTS["base"], **case["fields"]}
    if case["valid"]:
        order = OrderCreateRequest.model_validate(request)
        if "table_label" in request:
            assert order.table_label == request["table_label"].strip()
    else:
        with pytest.raises(ValidationError):
            OrderCreateRequest.model_validate(request)
