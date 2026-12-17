"""엔진과 세션 팩토리. 프로세스마다 엔진 하나를 만들어 함께 쓴다."""

from __future__ import annotations

from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def create_db_engine(url: URL) -> Engine:
    return create_engine(
        url,
        hide_parameters=True,  # 오류·로그에 저장하려던 값(손님 정보 등)을 남기지 않는다.
        pool_pre_ping=True,  # DB 재시작 뒤 끊긴 연결을 빌려주지 않는다.
        connect_args={"connect_timeout": 5, "options": "-c timezone=UTC"},
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    # 커밋 뒤에도 결과를 읽을 수 있게 만료시키지 않는다(커밋 뒤 숨은 재조회 방지).
    return sessionmaker(engine, expire_on_commit=False)
