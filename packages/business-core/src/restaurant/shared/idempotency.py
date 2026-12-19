"""업무 모듈의 쓰기 계약. 저장할 응답과 이벤트의 필드 경로를 각각 선언한다.

멱등 키가 필요한 업무(POST)는 WriteContract, 버전으로 중복을 막는 수정·삭제(PATCH·DELETE)는
ChangeContract다. 업무명 끝말이 종류를 정하므로 한 업무를 두 방식으로 선언할 수 없다.
"""

from __future__ import annotations

import calendar
import hmac
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from restaurant.shared.clock import to_kst, to_utc


class InvalidKey(ValueError):
    code = "IDEMPOTENCY_KEY_REQUIRED"


class KeyReused(Exception):
    code = "IDEMPOTENCY_KEY_REUSED"


class InProgress(Exception):
    code = "IDEMPOTENCY_IN_PROGRESS"


class WriteRolledBack(Exception):
    """커밋 확인 중단 후 재조회에서 성공하지 않았음을 확인했다. 같은 입력으로 재시도."""

    code = "WRITE_NOT_COMMITTED"


class ChangeUnconfirmed(Exception):
    """키 없는 변경의 커밋 결과를 모른다. 대상을 다시 조회해 버전을 확인한 뒤 판단한다."""

    code = "CHANGE_UNCONFIRMED"


class ExpiredKey(Exception):
    """이미 만료된 기록은 재실행하지 않는다. 호출자가 업무 결과를 대사해야 한다."""

    code = "IDEMPOTENCY_KEY_EXPIRED"


class ResultUnavailable(Exception):
    """이미 성공했지만 저장된 본문을 지금 계약으로 줄 수 없다. 재실행하지 않고 조회로 확인한다."""

    code = "IDEMPOTENCY_RESULT_UNAVAILABLE"


class VersionRequired(ValueError):
    """버전 비교가 필요한 변경에 If-Match 값이 없거나 잘못됐다."""

    code = "VALIDATION_FAILED"


class BusinessRejected(Exception):
    """업무가 명시적으로 거부한 경우만 사용한다. 코드는 응답에만 쓰고 저장하지 않는다."""

    def __init__(self, code: str, *, item_ids: tuple[UUID, ...] = ()) -> None:
        super().__init__(code)
        self.code = code
        self.item_ids = item_ids


@dataclass(frozen=True)
class Rejection:
    code: str
    item_ids: tuple[UUID, ...]


_KEYLESS_ENDINGS = (".update", ".delete")
_OPTION_STATUS = "catalog.option.sale_status.update"


@dataclass(frozen=True)
class WriteContract:
    """멱등 키가 필요한 업무. 저장한 응답을 재생하므로 응답 필드를 버전별로 남긴다.

    새 버전은 모든 서버가 읽을 수 있게 results에 먼저 배포하고 나서 result_version을 올린다.
    이전 버전은 마지막 기록이 만료될 때까지 지우지 않는다. 개인정보 정책이 바뀌어 더는 주면
    안 되는 필드는 해당 버전에서 빼거나 버전을 지운다. 그 기록은 ResultUnavailable이 된다.
    """

    operation: str
    results: Mapping[int, frozenset[str]]
    event_fields: Mapping[tuple[str, int], frozenset[str]] = field(default_factory=dict)
    result_version: int = 1

    def __post_init__(self) -> None:
        if self.operation.endswith(_KEYLESS_ENDINGS):
            raise ValueError("수정·삭제 업무는 ChangeContract로 선언하세요.")
        if self.result_version not in self.results or min(self.results) < 1:
            raise ValueError("현재 응답 버전의 허용 필드가 필요합니다.")


@dataclass(frozen=True)
class ChangeContract:
    """멱등 키 없는 수정·삭제. 응답을 저장하지 않으므로 재생할 수 없다.

    versioned=False는 옵션 판매 상태만 지정하는 기존 예외로 한정한다.
    """

    operation: str
    result_fields: frozenset[str]
    event_fields: Mapping[tuple[str, int], frozenset[str]] = field(default_factory=dict)
    versioned: bool = True

    def __post_init__(self) -> None:
        self.validate_policy()

    def validate_policy(self) -> None:
        if type(self.versioned) is not bool:
            raise ValueError("버전 비교 여부는 참 또는 거짓이어야 합니다.")
        if not self.versioned and self.operation != _OPTION_STATUS:
            raise ValueError("승인되지 않은 버전 비교 예외입니다.")
        if not self.operation.endswith(_KEYLESS_ENDINGS):
            raise ValueError("키 없는 업무명은 .update나 .delete로 끝나야 합니다.")


@dataclass(frozen=True)
class WriteRequest:
    contract: WriteContract
    key: str = field(repr=False)
    command: dict = field(repr=False)
    correlation_id: UUID
    approval_id: UUID | None = None


@dataclass(frozen=True)
class ChangeRequest:
    contract: ChangeContract
    expected_version: int | None
    command: dict = field(repr=False)
    correlation_id: UUID
    approval_id: UUID | None = None

    def __post_init__(self) -> None:
        self.validate_version()

    def validate_version(self) -> None:
        if not isinstance(self.contract, ChangeContract):
            raise TypeError("수정·삭제 계약이 필요합니다.")
        self.contract.validate_policy()
        version = self.expected_version
        if not self.contract.versioned:
            if set(self.command) != {"option_group_id", "option_id", "sale_status"} or self.command[
                "sale_status"
            ] not in ("on_sale", "sold_out"):
                raise ValueError("버전 예외는 옵션 판매 상태만 변경할 수 있습니다.")
            for key in ("option_group_id", "option_id"):
                value = self.command[key]
                if not isinstance(value, str) or str(UUID(value)) != value:
                    raise ValueError("옵션 그룹과 옵션의 UUID가 필요합니다.")
            if version is not None:
                raise ValueError("버전을 비교하지 않는 업무입니다.")
        elif not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise VersionRequired


@dataclass(frozen=True)
class OutboxEvent:
    type: str
    schema_version: int
    aggregate_id: UUID
    aggregate_version: int
    payload: dict = field(repr=False)
    causation_id: UUID | None = None


@dataclass(frozen=True)
class WriteSuccess:
    status: int
    body: dict = field(repr=False)
    target_type: str
    target_id: UUID
    events: tuple[OutboxEvent, ...] = ()

    def __post_init__(self) -> None:
        if not 200 <= self.status <= 299:
            raise ValueError("업무 거부는 BusinessRejected로 알립니다.")


@dataclass(frozen=True)
class Receipt:
    status: int
    body: dict = field(repr=False)
    version: int | None
    """저장한 응답 버전. 키 없는 변경은 저장하지 않으므로 None이다."""
    replayed: bool


type WriteOutcome = Receipt | Rejection


def validate_key(key: str) -> None:
    if not isinstance(key, str) or not key.strip() or len(key) > 64 or not key.isprintable():
        raise InvalidKey


def expires_at(start: datetime) -> datetime:
    local = to_kst(start)
    year, month = divmod(local.year * 12 + local.month - 1 + 3, 12)
    day = min(local.day, calendar.monthrange(year, month + 1)[1])
    return to_utc(local.replace(year=year, month=month + 1, day=day))


def _validate_json(value: object) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise ValueError("JSON 객체 키는 문자열이어야 합니다.")
            _validate_json(child)
    elif isinstance(value, list):
        for child in value:
            _validate_json(child)
    elif value is not None and not isinstance(value, (str, int, float, bool)):
        raise ValueError("검증한 JSON 입력이 필요합니다.")


def canonical(command: dict) -> bytes:
    _validate_json(command)
    return json.dumps(command, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


@dataclass(frozen=True)
class InputHasher:
    """버전마다 정규화 규칙과 독립 HMAC 키를 고정한다. 이전 키가 없으면 실행 중지."""

    active: int
    keys: Mapping[int, bytes] = field(repr=False)

    def __post_init__(self):
        if self.active not in self.keys or any(
            version < 1 or len(key) < 32 for version, key in self.keys.items()
        ):
            raise ValueError("버전별 32바이트 이상 독립 키가 필요합니다.")

    def digest(self, command: dict, *, version: int | None = None) -> bytes:
        key = self.keys.get(self.active if version is None else version)
        if key is None:
            raise ValueError("저장 당시의 해시 키가 필요합니다.")
        return hmac.digest(key, canonical(command), "sha256")


# 현재 계약상 허용 목록에도 들어갈 수 없는 개인정보와 비밀값.
# 업무상 예외는 이벤트별 보존·삭제 절차를 먼저 계약 리뷰한다.
_SENSITIVE = frozenset(
    {
        "phone",
        "customer_name",
        "address",
        "address_detail",
        "contact",
        "contact_masked",
        "memo",
        "store_request",
        "rider_request",
        "authorization",
        "token",
        "password",
        "jwt",
    }
)


def checked_body(body: dict, fields: frozenset[str]) -> dict:
    """중첩 객체와 배열에도 잎 필드 허용 목록 적용. 모르는 필드는 저장 전에 거부."""

    def check(value: object, path: str) -> None:
        if isinstance(value, dict):
            for name, child in value.items():
                if not name or "." in name or name.casefold() in _SENSITIVE:
                    raise ValueError("잘못된 필드 경로입니다.")
                sub = f"{path}.{name}" if path else name
                if sub not in fields and not any(f.startswith(sub + ".") for f in fields):
                    raise ValueError("저장 계약에 없는 필드입니다.")
                check(child, sub)
        elif isinstance(value, list):
            for child in value:
                check(child, path)
        elif path not in fields:
            raise ValueError("저장 계약에 없는 값입니다.")

    if not isinstance(body, dict):
        raise ValueError("저장할 JSON 객체가 필요합니다.")
    copy = json.loads(canonical(body))
    check(copy, "")
    return copy


def replayed_body(contract: WriteContract, version: int, body: dict) -> dict:
    """저장 당시 버전의 허용 필드로 검사한다. 줄 수 없으면 내용 없이 중단한다."""
    fields = contract.results.get(version)
    if fields is not None:
        try:
            return checked_body(body, fields)
        except ValueError:
            pass
    raise ResultUnavailable
