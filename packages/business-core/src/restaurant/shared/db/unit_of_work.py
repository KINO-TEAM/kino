"""업무 실행 한 번의 트랜잭션 경계."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy.orm import Session, sessionmaker

_in_write_handler: ContextVar[bool] = ContextVar("kino_in_write_handler", default=False)


@contextmanager
def write_handler() -> Iterator[None]:
    """공통 쓰기의 handler가 도는 동안 별개 트랜잭션을 새로 열지 못하게 한다."""
    token = _in_write_handler.set(True)
    try:
        yield
    finally:
        _in_write_handler.reset(token)


class UnitOfWork:
    """Application Service가 `with uow() as session:`으로 트랜잭션 하나를 연다.

    블록이 끝나면 커밋하고 예외가 나면 모두 되돌린다. 블록 안에서 commit/rollback을
    직접 부르지 않고, 외부 API·LLM 호출이나 화면 전송을 넣지 않는다. 블록 안에서
    uow()를 다시 부르면 별개의 트랜잭션이 되므로 session을 인자로 넘긴다.
    공통 쓰기의 handler 안에서 다시 부르면 실행 전에 거부한다.
    """

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    @contextmanager
    def __call__(self) -> Iterator[Session]:
        if _in_write_handler.get():
            raise RuntimeError("handler 안에서는 새 트랜잭션 대신 받은 session을 쓰세요.")
        with self._session_factory.begin() as session:
            yield session
