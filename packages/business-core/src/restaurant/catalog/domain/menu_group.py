"""메뉴 그룹 등록 입력. 이름은 계약과 같이 앞뒤 공백을 먼저 제거한다."""

from dataclasses import dataclass
from typing import Self


class MenuGroupError(ValueError):
    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


@dataclass(frozen=True, slots=True)
class NewMenuGroup:
    name: str
    description: str | None

    @classmethod
    def create(cls, name: str, description: str | None = None) -> Self:
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40:
            raise MenuGroupError("name", "메뉴 그룹 이름을 1~40자로 입력해 주세요.")
        if description is not None and (not isinstance(description, str) or len(description) > 200):
            raise MenuGroupError("description", "설명을 200자 이내로 입력해 주세요.")
        return cls(name.strip(), description)
