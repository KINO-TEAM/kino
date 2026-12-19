"""등록 전 옵션 구성 규칙. 판매 중지 여부는 그룹의 설정 수량에 영향을 주지 않는다."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Self

from restaurant.catalog.domain.menu_item import SaleStatus
from restaurant.shared.money import Money


class OptionError(ValueError):
    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


class PriceRule(StrEnum):
    SUM = "sum"
    MAX = "max"


def _name(name: str) -> str:
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40:
        raise OptionError("name", "이름을 1~40자로 입력해 주세요.")
    return name.strip()


@dataclass(frozen=True, slots=True)
class NewOption:
    name: str
    price_delta: Money
    sale_status: SaleStatus = SaleStatus.ON_SALE
    max_quantity: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _name(self.name))
        if not isinstance(self.price_delta, Money):
            raise OptionError("price_delta", "추가 금액은 0원 이상이어야 해요.")
        if type(self.max_quantity) is not int or not 1 <= self.max_quantity <= 10:
            raise OptionError("max_quantity", "최대 수량을 1~10개로 입력해 주세요.")
        try:
            status = SaleStatus(self.sale_status)
        except (TypeError, ValueError):
            raise OptionError("sale_status", "판매 상태를 확인해 주세요.") from None
        object.__setattr__(self, "sale_status", status)


@dataclass(frozen=True, slots=True)
class NewOptionGroup:
    name: str
    min_select: int
    max_select: int
    options: tuple[NewOption, ...]
    price_rule: PriceRule
    sort_order: int | None

    @classmethod
    def create(
        cls,
        *,
        name: str,
        min_select: int,
        max_select: int,
        options: Sequence[NewOption],
        price_rule: str = PriceRule.SUM,
        sort_order: int | None = None,
    ) -> Self:
        if not options or not all(isinstance(o, NewOption) for o in options):
            raise OptionError("options", "옵션을 한 개 이상 등록해 주세요.")
        if type(max_select) is not int or not 1 <= max_select <= sum(
            o.max_quantity for o in options
        ):
            raise OptionError("max_select", "최대 선택 수는 1 이상, 전체 옵션 수량 이하여야 해요.")
        if type(min_select) is not int or not 0 <= min_select <= max_select:
            raise OptionError("min_select", "최소 선택 수는 0 이상, 최대 선택 수 이하여야 해요.")
        if sort_order is not None and (type(sort_order) is not int or sort_order < 0):
            raise OptionError("sort_order", "표시 순서는 0 이상 정수여야 해요.")
        try:
            rule = PriceRule(price_rule)
        except (TypeError, ValueError):
            raise OptionError("price_rule", "가격 규칙은 sum 또는 max예요.") from None
        return cls(_name(name), min_select, max_select, tuple(options), rule, sort_order)
