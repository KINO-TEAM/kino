"""라우터가 Application Service에 넘길 공통 의존성."""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from restaurant.access.public import AuthenticatedUser, StoreAccess, UnauthenticatedError
from restaurant.shared.db import UnitOfWork

bearer = HTTPBearer(auto_error=False)


def get_unit_of_work(request: Request) -> UnitOfWork:
    return request.app.state.unit_of_work


UnitOfWorkDep = Annotated[UnitOfWork, Depends(get_unit_of_work)]


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AuthenticatedUser:
    verifier = request.app.state.token_verifier
    if verifier is None or credentials is None:
        raise UnauthenticatedError
    return verifier.verify(credentials.credentials)


CurrentUserDep = Annotated[AuthenticatedUser, Depends(get_current_user)]


def get_store_access(unit_of_work: UnitOfWorkDep) -> StoreAccess:
    return StoreAccess(unit_of_work)


StoreAccessDep = Annotated[StoreAccess, Depends(get_store_access)]
