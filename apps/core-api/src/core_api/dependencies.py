"""라우터가 Application Service에 넘길 공통 의존성."""

from typing import Annotated

from fastapi import Depends, Request
from restaurant.shared.db import UnitOfWork


def get_unit_of_work(request: Request) -> UnitOfWork:
    return request.app.state.unit_of_work


UnitOfWorkDep = Annotated[UnitOfWork, Depends(get_unit_of_work)]
