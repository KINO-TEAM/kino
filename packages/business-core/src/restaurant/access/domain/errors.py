"""접근이 거부된 이유. 값(토큰·매장 ID)은 담지 않는다."""


class AccessError(Exception):
    """접근이 거부됐다."""


class UnauthenticatedError(AccessError):
    """누구인지 확인하지 못했다(토큰 없음·만료·위조)."""

    def __init__(self) -> None:
        super().__init__("로그인이 필요해요.")


class StoreNotFoundError(AccessError):
    """매장이 없거나 소속이 아니다. 남의 매장이 있는지 알 수 없게 둘을 구분하지 않는다."""

    def __init__(self) -> None:
        super().__init__("매장을 찾을 수 없어요.")


class PermissionDeniedError(AccessError):
    """소속은 맞지만 역할에 그 권한이 없다."""

    def __init__(self) -> None:
        super().__init__("이 작업을 할 권한이 없어요.")
