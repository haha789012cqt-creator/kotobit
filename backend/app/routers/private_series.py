"""Private video requests must be authenticated, including subsequent Range requests."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse

from ..auth import User, require_permission
from ..config import get_settings
from ..private_library import available, video_path
from . import Db

router = APIRouter(prefix="/private-series", tags=["private-series"])
Reader = Annotated[User, Depends(require_permission("vocab.read"))]


def _edition(conn: Db, user: Reader) -> dict:
    edition = available(conn, user)
    if not edition:
        raise HTTPException(404, "Unknown edition")
    return edition


@router.get("/current")
def private_series(response: Response, edition: Annotated[dict, Depends(_edition)]) -> dict:
    response.headers["Cache-Control"] = "private, no-store"
    return edition


@router.head("/media/{asset}", include_in_schema=False)
@router.get("/media/{asset}")
def video(asset: str, edition: Annotated[dict, Depends(_edition)]) -> FileResponse:
    episode = next((e for e in edition["episodes"] if e["asset"] == asset), None)
    if episode is None:
        raise HTTPException(404, "Unknown episode")
    path = video_path(get_settings(), asset)
    if path.is_symlink() or not path.is_file() or path.stat().st_size != episode["size"]:
        raise HTTPException(404, "Missing episode")
    return FileResponse(
        path,
        media_type="video/mp4",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "same-origin",
        },
    )
