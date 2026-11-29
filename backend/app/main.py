from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath
from typing import TypedDict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

from .config import PROJECT_DIR, get_settings
from .db import init_db, seed_if_empty
from .routers import Db, ai, decks, nlp, packs, review, tts, words

VERSION = "0.1.0"


class Health(TypedDict):
    status: str
    version: str
    db_words: int
    db_decks: int
    llm_configured: bool


class MediaFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        if PurePosixPath(path).suffix == ".tmp":
            raise HTTPException(404)
        response = await super().get_response(path, scope)
        max_age = "31536000, immutable" if path.startswith("tts/") else "604800"
        response.headers["Cache-Control"] = f"public, max-age={max_age}"
        return response


class FrontendFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        first_segment = path.split("/", 1)[0]
        if first_segment in {"api", "media"}:
            raise HTTPException(404)
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or first_segment == "assets" or PurePosixPath(path).suffix:
                raise
            response = await super().get_response("index.html", scope)
            path = "index.html"
        if path == "index.html":
            response.headers["Cache-Control"] = "no-cache"
        return response


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    init_db()
    seed_if_empty()
    yield


def create_app(frontend_dir: Path = PROJECT_DIR / "frontend" / "dist") -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Kotobit", version=VERSION, lifespan=lifespan)
    if settings.APP_ENV == "development":
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    for module in (decks, words, review, tts, nlp, ai, packs):
        app.include_router(module.router, prefix="/api")

    @app.get("/api/health")
    def health(conn: Db) -> Health:
        counts = conn.execute("SELECT (SELECT count(*) FROM words), (SELECT count(*) FROM decks)").fetchone()
        return Health(status="ok", version=VERSION, db_words=counts[0], db_decks=counts[1],
                      llm_configured=settings.llm_configured)

    app.mount("/media", MediaFiles(directory=settings.DATA_DIR / "media", check_dir=False), name="media")
    if (frontend_dir / "index.html").is_file():
        app.mount("/", FrontendFiles(directory=frontend_dir), name="frontend")
    return app


app = create_app()
