"""업무 실행 한 번의 트랜잭션 경계."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session, sessionmaker


class UnitOfWork:
    """Application Service가 `with uow() as session:`으로 트랜잭션 하나를 연다.

    블록이 끝나면 커밋하고 예외가 나면 모두 되돌린다. 블록 안에서 commit/rollback을
    직접 부르지 않고, 외부 API·LLM 호출이나 화면 전송을 넣지 않는다. 블록 안에서
    uow()를 다시 부르면 별개의 트랜잭션이 되므로 session을 인자로 넘긴다.
    """

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    @contextmanager
    def __call__(self) -> Iterator[Session]:
        with self._session_factory.begin() as session:
            yield session
