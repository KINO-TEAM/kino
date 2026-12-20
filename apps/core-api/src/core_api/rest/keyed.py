"""HTTP mapping for a keyed creation with a module-specific business error."""

from typing import Annotated

from fastapi import Header, Request, Response
from restaurant.shared.idempotency import (
    ExpiredKey,
    InProgress,
    InvalidKey,
    KeyReused,
    Rejection,
    ResultUnavailable,
    WriteRolledBack,
)

from core_api.access_errors import problem

Key = Annotated[list[str] | None, Header(alias="Idempotency-Key")]


def create_once(
    request: Request,
    response: Response,
    keys: Key,
    action,
    on_rejection,
    *,
    unknown_message="다시 등록하기 전에 목록을 확인해 주세요.",
):
    hasher = request.app.state.input_hasher
    if not keys or len(keys) != 1:
        return problem(request, 400, InvalidKey.code, "요청 키를 하나만 지정해 주세요.")
    if hasher is None:
        return problem(request, 503, "WRITE_UNAVAILABLE", "저장 설정을 확인해 주세요.")
    try:
        result = action(key=keys[0], correlation_id=request.state.correlation_id, hasher=hasher)
    except InvalidKey:
        return problem(request, 400, InvalidKey.code, "요청 키를 확인해 주세요.")
    except KeyReused:
        return problem(request, 422, KeyReused.code, "같은 키로 다른 입력을 보낼 수 없어요.")
    except InProgress:
        return problem(request, 409, InProgress.code, "잠시 뒤 같은 키로 확인해 주세요.")
    except (ExpiredKey, ResultUnavailable) as exc:
        return problem(request, 409, exc.code, unknown_message)
    except WriteRolledBack:
        return problem(request, 503, WriteRolledBack.code, "같은 키로 다시 시도해 주세요.")
    if isinstance(result, Rejection):
        return on_rejection(request, result)
    if result.replayed:
        response.headers["Idempotent-Replayed"] = "true"
    response.status_code = result.status
    return result.body
