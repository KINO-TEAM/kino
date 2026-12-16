"""금액 값 객체. 규칙은 ADR-005: 정수 원 단위, 통화 KRW, 계산은 서버만 한다."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

KRW = "KRW"


class MoneyError(ValueError):
    """금액 형식이 ADR-005 규칙에 맞지 않는다."""


def _is_int(value: Any) -> bool:
    # bool은 int의 하위 타입이라 따로 막는다.
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True, slots=True)
class Money:
    amount: int
    currency: str = KRW

    def __post_init__(self) -> None:
        if not _is_int(self.amount):
            raise MoneyError("금액은 정수 원이어야 해요.")
        if self.amount < 0:
            raise MoneyError("금액은 0 이상이어야 해요.")
        if self.currency != KRW:
            raise MoneyError("통화는 KRW만 써요.")

    @classmethod
    def won(cls, amount: int) -> Money:
        return cls(amount, KRW)

    @classmethod
    def total(cls, amounts: Iterable[Money]) -> Money:
        result = cls.won(0)
        for money in amounts:
            result = result + money
        return result

    def __add__(self, other: Money) -> Money:
        if not isinstance(other, Money):
            return NotImplemented
        return Money(self.amount + other.amount, self.currency)

    def __mul__(self, quantity: int) -> Money:
        if not _is_int(quantity) or quantity < 0:
            raise MoneyError("수량은 0 이상 정수여야 해요.")
        return Money(self.amount * quantity, self.currency)

    def to_contract(self) -> dict[str, Any]:
        return {"amount": self.amount, "currency": self.currency}

    @classmethod
    def from_contract(cls, payload: Mapping[str, Any]) -> Money:
        if set(payload) != {"amount", "currency"}:
            raise MoneyError("금액은 amount와 currency만 받아요.")
        return cls(payload["amount"], payload["currency"])
