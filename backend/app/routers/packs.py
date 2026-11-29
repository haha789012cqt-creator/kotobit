import json
import zlib
from pathlib import PurePosixPath
from typing import Annotated
from zipfile import BadZipFile

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import ValidationError

from ..config import get_settings
from ..pack_archive import import_zip_pack, read_pack
from ..packs import Pack, PackReport, export_pack, import_pack_dict
from . import Db

router = APIRouter(prefix="/packs", tags=["packs"])
MAX_UPLOAD_BYTES = 50 * 1024**2


@router.post("/import")
def import_pack(file: Annotated[UploadFile, File()], conn: Db) -> PackReport:
    suffix = PurePosixPath(file.filename or "").suffix.lower()
    if suffix not in {".json", ".zip"}:
        raise HTTPException(400, "Content packs must be .json or .zip")
    if file.file.seek(0, 2) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Content pack exceeds 50 MiB")
    file.file.seek(0)
    try:
        if suffix == ".zip":
            return import_zip_pack(conn, file.file, get_settings().DATA_DIR)
        return import_pack_dict(conn, read_pack(file.file))
    except (BadZipFile, EOFError, NotImplementedError, zlib.error) as exc:
        raise HTTPException(400, "Invalid ZIP content pack") from exc
    except (ValidationError, json.JSONDecodeError, UnicodeError, RecursionError) as exc:
        raise HTTPException(400, "Invalid content pack JSON or schema") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/export/{deck_id}", response_model_exclude_none=True)
def export(deck_id: str, conn: Db) -> Pack:
    pack = export_pack(conn, deck_id)
    if pack is None:
        raise HTTPException(404, "Deck not found")
    return pack
