import sqlite3
from typing import Annotated

from fastapi import Depends, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.responses import JSONResponse

from ..db import get_db
from ..schemas import MAX_SQLITE_INTEGER

Db = Annotated[sqlite3.Connection, Depends(get_db)]
WordId = Annotated[int, Path(gt=0, le=MAX_SQLITE_INTEGER)]
PageLimit = Annotated[int, Query(ge=1, le=100)]
PageOffset = Annotated[int, Query(ge=0, le=MAX_SQLITE_INTEGER)]


class CredentialRoute(APIRoute):
    """Don't reflect passwords or other submitted credentials on validation failures."""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def validated(request: Request):
            try:
                return await handle(request)
            except RequestValidationError as exc:
                details = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
                return JSONResponse({"detail": details}, status_code=422)

        return validated
