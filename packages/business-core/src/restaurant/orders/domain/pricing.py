"""주문 금액 계산과 항목 스냅샷. 계약: docs/contracts/menu-orders-v1-draft.md §3.

메뉴 정보는 catalog 공개 서비스 get_orderable_items가 돌려주는 값을 OrderableItem으로 받는다.
이 모듈은 catalog를 import하지 않는다(Domain은 다른 모듈을 몰라야 한다).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from restaurant.shared.money import Money

QUANTITY_MIN = 1
QUANTITY_MAX = 99


class OrderInputInvalid(ValueError):
    """VALIDATION_FAILED로 응답할 입력 오류. field는 계약의 필드 경로다."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


class MenuItemNotFound(LookupError):
    """주문 항목의 메뉴가 없거나 다른 매장 메뉴다 (422 MENU_ITEM_NOT_FOUND)."""

    def __init__(self, menu_item_ids: tuple[UUID, ...]) -> None:
        super().__init__("주문할 수 없는 메뉴가 있어요.")
        self.menu_item_ids = menu_item_ids


class MenuItemSoldOut(Exception):
    """주문 항목에 품절 메뉴가 있다 (409 MENU_ITEM_SOLD_OUT)."""

    def __init__(self, menu_item_ids: tuple[UUID, ...], names: tuple[str, ...]) -> None:
        super().__init__(f"{', '.join(names)}은(는) 지금 품절이에요.")
        self.menu_item_ids = menu_item_ids
        self.names = names


@dataclass(frozen=True, slots=True)
class OrderableItem:
    """주문 시점의 메뉴 정보 (catalog 공개 서비스 결과)."""

    name: str
    price: Money
    on_sale: bool


@dataclass(frozen=True, slots=True)
class OrderLineRequest:
    menu_item_id: UUID
    quantity: int


@dataclass(frozen=True, slots=True)
class PricedLine:
    """주문 당시 스냅샷. 메뉴가 나중에 바뀌어도 그대로 둔다."""

    menu_item_id: UUID
    name: str
    unit_price: Money
    quantity: int
    line_total: Money


@dataclass(frozen=True, slots=True)
class PricedOrder:
    lines: tuple[PricedLine, ...]
    total: Money


def _unique(ids: Sequence[UUID]) -> tuple[UUID, ...]:
    return tuple(dict.fromkeys(ids))


def price_order(
    lines: Sequence[OrderLineRequest], menu: Mapping[UUID, OrderableItem]
) -> PricedOrder:
    """요청 줄을 서버 가격으로 계산한다. 같은 메뉴가 여러 줄이면 그대로 여러 줄로 둔다.

    검사 순서: 입력 형식 → 없는 메뉴 → 품절. 하나라도 걸리면 아무 줄도 만들지 않는다.
    """
    if not lines:
        raise OrderInputInvalid("items", "주문 항목이 1개 이상 있어야 해요.")
    for index, line in enumerate(lines):
        quantity = line.quantity
        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or not QUANTITY_MIN <= quantity <= QUANTITY_MAX
        ):
            raise OrderInputInvalid(
                f"items[{index}].quantity",
                f"수량은 {QUANTITY_MIN}~{QUANTITY_MAX}개예요.",
            )

    missing = _unique([line.menu_item_id for line in lines if line.menu_item_id not in menu])
    if missing:
        raise MenuItemNotFound(missing)

    sold_out = _unique([line.menu_item_id for line in lines if not menu[line.menu_item_id].on_sale])
    if sold_out:
        raise MenuItemSoldOut(sold_out, tuple(menu[item_id].name for item_id in sold_out))

    priced = tuple(
        PricedLine(
            menu_item_id=line.menu_item_id,
            name=menu[line.menu_item_id].name,
            unit_price=menu[line.menu_item_id].price,
            quantity=line.quantity,
            line_total=menu[line.menu_item_id].price * line.quantity,
        )
        for line in lines
    )
    return PricedOrder(lines=priced, total=Money.total(line.line_total for line in priced))
