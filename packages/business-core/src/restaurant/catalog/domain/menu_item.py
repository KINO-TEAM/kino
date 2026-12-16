"""메뉴 등록 입력 규칙. 계약: docs/contracts/menu-orders-v1-draft.md §2 MenuItem.

같은 매장 안 이름 중복은 계약 초안의 임시값(허용)을 따라 여기서 검사하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from restaurant.shared.money import Money


class SaleStatus(StrEnum):
    ON_SALE = "on_sale"
    SOLD_OUT = "sold_out"


class MenuItemRules:
    NAME_MAX_LENGTH = 40

    class Invalid(ValueError):
        """VALIDATION_FAILED로 응답할 입력 오류. field는 계약의 필드 이름이다."""

        def __init__(self, field: str, message: str) -> None:
            super().__init__(message)
            self.field = field


def _invalid(field: str, message: str) -> MenuItemRules.Invalid:
    return MenuItemRules.Invalid(field, message)


@dataclass(frozen=True, slots=True)
class NewMenuItem:
    """검증을 통과한 메뉴 등록 입력. ID·시각·version·정렬 기본값은 저장 계층이 정한다."""

    name: str
    price: Money
    sale_status: SaleStatus
    sort_order: int | None

    @classmethod
    def create(
        cls,
        *,
        name: str,
        price: Money,
        sale_status: str = SaleStatus.ON_SALE,
        sort_order: int | None = None,
    ) -> NewMenuItem:
        if not isinstance(name, str) or not name.strip():
            raise _invalid("name", "메뉴 이름을 입력해 주세요.")
        name = name.strip()
        if len(name) > MenuItemRules.NAME_MAX_LENGTH:
            raise _invalid("name", f"메뉴 이름은 {MenuItemRules.NAME_MAX_LENGTH}자까지예요.")
        if not isinstance(price, Money):
            raise _invalid("price", "가격 형식이 올바르지 않아요.")
        try:
            status = SaleStatus(sale_status)
        except ValueError:
            raise _invalid("sale_status", "판매 상태는 on_sale 또는 sold_out이에요.") from None
        if sort_order is not None and (
            not isinstance(sort_order, int) or isinstance(sort_order, bool) or sort_order < 0
        ):
            raise _invalid("sort_order", "표시 순서는 0 이상 정수예요.")
        return cls(name=name, price=price, sale_status=status, sort_order=sort_order)
