"""POS 주문 당시의 서버 가격. 메뉴 소속·판매 여부는 저장 전에 서비스가 검증한다."""

from dataclasses import dataclass
from uuid import UUID

from restaurant.shared.money import Money

from .pricing import QUANTITY_MAX, QUANTITY_MIN, OrderInputInvalid

# POS v1의 이름·수량 한도와 PostgreSQL bigint 저장 범위.
_MAX_AMOUNT = 2**63 - 1


def _check_label(field: str, name: str) -> None:
    if not isinstance(name, str) or not name.strip() or len(name) > 40:
        raise OrderInputInvalid(field, "이름을 1~40자로 입력해 주세요.")


@dataclass(frozen=True, slots=True)
class OptionSnapshot:
    option_group_id: UUID
    option_group_name: str
    price_rule: str
    option_id: UUID
    name: str
    price_delta: Money
    quantity: int

    def __post_init__(self):
        _check_label("options.name", self.name)
        _check_label("options.option_group_name", self.option_group_name)
        if self.price_rule not in ("sum", "max"):
            raise OrderInputInvalid("price_rule", "옵션 계산 방식을 확인해 주세요.")
        if type(self.quantity) is not int or not 1 <= self.quantity <= 10:
            raise OrderInputInvalid("options.quantity", "옵션 수량은 1~10개예요.")
        if not isinstance(self.price_delta, Money):
            raise OrderInputInvalid("price_delta", "옵션 금액을 확인해 주세요.")


@dataclass(frozen=True, slots=True)
class ItemSnapshot:
    menu_item_id: UUID
    name: str
    base_price: Money
    quantity: int
    options: tuple[OptionSnapshot, ...] = ()

    def __post_init__(self):
        _check_label("items.name", self.name)
        if type(self.quantity) is not int or not QUANTITY_MIN <= self.quantity <= QUANTITY_MAX:
            raise OrderInputInvalid("items.quantity", "수량은 1~99개예요.")
        if not isinstance(self.base_price, Money):
            raise OrderInputInvalid("base_price", "기본 금액을 확인해 주세요.")
        object.__setattr__(self, "options", tuple(self.options))
        if len({o.option_id for o in self.options}) != len(self.options):
            raise OrderInputInvalid("options", "같은 옵션은 수량으로 합쳐 주세요.")
        rules = {}
        for o in self.options:
            if rules.setdefault(o.option_group_id, o.price_rule) != o.price_rule:
                raise OrderInputInvalid("options", "한 그룹의 가격 규칙이 서로 달라요.")

    @property
    def unit_price(self) -> Money:
        total = self.base_price
        highest: dict[UUID, int] = {}
        for option in self.options:
            if option.price_rule == "sum":
                total += option.price_delta * option.quantity
            else:
                key = option.option_group_id
                highest[key] = max(highest.get(key, 0), option.price_delta.amount)
        return total + Money.won(sum(highest.values()))

    @property
    def line_total(self) -> Money:
        return self.unit_price * self.quantity


@dataclass(frozen=True, slots=True)
class Adjustment:
    kind: str
    name: str
    amount: Money

    def __post_init__(self):
        if self.kind not in ("discount", "delivery_fee", "packaging_fee", "other_fee"):
            raise OrderInputInvalid("adjustments.kind", "조정 유형을 확인해 주세요.")
        if not isinstance(self.name, str) or not 1 <= len(self.name) <= 40:
            raise OrderInputInvalid("adjustments.name", "조정 이름을 확인해 주세요.")
        if not isinstance(self.amount, Money) or self.amount.amount > _MAX_AMOUNT:
            raise OrderInputInvalid("adjustments.amount", "조정 금액을 확인해 주세요.")


@dataclass(frozen=True, slots=True)
class OrderSnapshot:
    store_id: UUID
    items: tuple[ItemSnapshot, ...]
    adjustments: tuple[Adjustment, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "items", tuple(self.items))
        object.__setattr__(self, "adjustments", tuple(self.adjustments))
        if not self.items:
            raise OrderInputInvalid("items", "주문 항목이 1개 이상 있어야 해요.")
        if self.items_total.amount > _MAX_AMOUNT or self._amount() > _MAX_AMOUNT:
            raise OrderInputInvalid("total", "저장할 수 있는 주문 금액을 초과했어요.")
        if self._amount() < 0:
            raise OrderInputInvalid("adjustments", "할인 후 주문 금액이 음수예요.")

    @property
    def items_total(self) -> Money:
        return Money.total(item.line_total for item in self.items)

    def _amount(self) -> int:
        return self.items_total.amount + sum(
            -a.amount.amount if a.kind == "discount" else a.amount.amount for a in self.adjustments
        )

    @property
    def total(self) -> Money:
        return Money.won(self._amount())
