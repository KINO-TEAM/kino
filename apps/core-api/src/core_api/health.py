"""서버 상태 확인. 상태 점검 경로는 기존 status 응답을 유지한다."""

import logging

from fastapi import APIRouter, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from core_api.dependencies import UnitOfWorkDep

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    """프로세스가 응답한다. DB는 보지 않는다."""
    return {"status": "ok"}


@router.get("/ready", responses={503: {"description": "DB에 연결할 수 없음"}})
def ready(unit_of_work: UnitOfWorkDep, response: Response) -> dict[str, str]:
    """앱 계정으로 DB에 질의할 수 있다."""
    try:
        with unit_of_work() as session:
            session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        # 접속 정보가 섞일 수 있는 원문 대신 오류 종류만 남긴다.
        logger.warning("database not ready: %s", type(error).__name__)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable"}
    return {"status": "ok"}
