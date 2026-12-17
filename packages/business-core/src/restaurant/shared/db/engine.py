"""엔진과 세션 팩토리. 프로세스마다 엔진 하나를 만들어 함께 쓴다."""

from __future__ import annotations

from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

IDLE_IN_TRANSACTION_SECONDS = 30

# 앱 쪽에서 응답 없는 DB를 약 25초 안에 알아챈다. 없으면 COMMIT 응답을 기다리는 스레드가
# OS 기본값(유휴 2시간, 재전송 약 15분)까지 멈춘다. 이미 보낸 데이터의 확인 응답이 없을 때는
# keepalive가 동작하지 않으므로 tcp_user_timeout도 함께 둔다.
TCP_OPTIONS = {
    "keepalives_idle": 10,
    "keepalives_interval": 5,
    "keepalives_count": 3,
    "tcp_user_timeout": 25_000,
}


def create_db_engine(
    url: URL, *, idle_in_transaction_seconds: int = IDLE_IN_TRANSACTION_SECONDS
) -> Engine:
    """앱이 사라진 트랜잭션은 DB가 idle_in_transaction_seconds 뒤에 끝낸다(ADR-010).

    SQL을 실행하는 동안은 세지 않는다. 트랜잭션을 연 채 SQL 사이에서 쉬는 시간만 센다.
    """
    if idle_in_transaction_seconds < 1:
        raise ValueError("0은 제한 없음이라 허용하지 않습니다.")  # 끊긴 요청이 잠금을 계속 잡는다.
    timeout = f"idle_in_transaction_session_timeout={idle_in_transaction_seconds * 1000}"
    return create_engine(
        url,
        hide_parameters=True,  # 오류·로그에 저장하려던 값(손님 정보 등)을 남기지 않는다.
        pool_pre_ping=True,  # DB 재시작 뒤 끊긴 연결을 빌려주지 않는다.
        connect_args={
            "connect_timeout": 5,
            "options": f"-c timezone=UTC -c {timeout}",
            **TCP_OPTIONS,
        },
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    # 커밋 뒤에도 결과를 읽을 수 있게 만료시키지 않는다(커밋 뒤 숨은 재조회 방지).
    return sessionmaker(engine, expire_on_commit=False)
