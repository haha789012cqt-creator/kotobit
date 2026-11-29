import sqlite3
from typing import Annotated

from fastapi import Depends, Path, Query

from ..db import get_db
from ..schemas import MAX_SQLITE_INTEGER

Db = Annotated[sqlite3.Connection, Depends(get_db)]
WordId = Annotated[int, Path(gt=0, le=MAX_SQLITE_INTEGER)]
PageLimit = Annotated[int, Query(ge=1, le=100)]
PageOffset = Annotated[int, Query(ge=0, le=MAX_SQLITE_INTEGER)]
