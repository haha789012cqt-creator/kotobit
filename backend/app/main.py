import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath
from typing import TypedDict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import Scope

from .auth import SESSION_COOKIE, session_user
from .config import PROJECT_DIR, get_settings
from .db import connect, init_db, seed_if_empty
from .import_reading import backfill_scene_timings
from .media_storage import MediaCapacityError
from .response_transfer import StudyJsonCompression, accepts_gzip
from .routers import Db, admin, ai, arcade, auth, beacon, decks, nlp, notebook, packs, private_series, reading, review, tts, words

VERSION = "0.1.0"


class Health(TypedDict):
    status: str
    version: str
    db_words: int
    db_decks: int
    llm_configured: bool
    auth_enabled: bool


class MediaFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        media_path = PurePosixPath(path)
        if media_path.suffix.casefold() == ".tmp":
            raise HTTPException(404)
        parts = media_path.parts
        root = parts[0].casefold() if parts else ""
        if root in {"private-clips", "history"}:
            is_history = root == "history"
            if len(parts) < (3 if is_history else 4):
                raise HTTPException(404)
            token = Request(scope).cookies.get(SESSION_COOKIE)
            if not await run_in_threadpool(self._allows_private_media, token, parts[1], is_history):
                raise HTTPException(404)
            response = await super().get_response(path, scope)
            response.headers["Cache-Control"] = "private, no-store"
            if is_history:
                response.headers["X-Content-Type-Options"] = "nosniff"
            return response
        response = await super().get_response(path, scope)
        if root == "series" and PurePosixPath(path).suffix in {".vtt", ".json"}:
            response.headers["Cache-Control"] = "public, no-cache"
            return response
        max_age = "31536000, immutable" if path.startswith("tts/") else "604800"
        response.headers["Cache-Control"] = f"public, max-age={max_age}"
        return response

    @staticmethod
    def _allows_private_media(token: str | None, owner: str, history: bool) -> bool:
        if not token:
            return False
        with connect() as conn:
            user = session_user(conn, token)
            return user is not None and owner == (f"u{user['id']}" if history else str(user["id"]))


class FrontendFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        first_segment = path.split("/", 1)[0]
        if first_segment in {"api", "media"}:
            raise HTTPException(404)
        hashed = bool(re.fullmatch(r"assets/[^/]+-[A-Za-z0-9_-]{8}\.(?:js|css|webp|mp4|png|jpe?g|vtt|woff2?|ttf|wasm)", path))
        suffix = PurePosixPath(path).suffix
        mime = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                ".ttf": "font/ttf", ".wasm": "application/wasm"}.get(suffix)
        precompressed = hashed and mime is not None
        request_headers = Request(scope).headers
        if precompressed and "range" not in request_headers and accepts_gzip(request_headers.get("accept-encoding", "")):
            try:
                response = await super().get_response(path + ".gz", scope)
            except HTTPException as exc:
                if exc.status_code != 404:
                    raise
            else:
                response.headers["Content-Type"] = mime
                response.headers["Content-Encoding"] = "gzip"
                response.headers["Accept-Ranges"] = "none"
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                response.headers.add_vary_header("Accept-Encoding")
                return response
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or first_segment == "assets" or PurePosixPath(path).suffix:
                raise
            response = await super().get_response("index.html", scope)
            path = "index.html"
        if path == "index.html":
            response.headers["Cache-Control"] = "no-cache"
        elif hashed:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        if precompressed:
            response.headers.add_vary_header("Accept-Encoding")
        return response


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    init_db()
    seed_if_empty()
    backfill_scene_timings()
    yield


def create_app(frontend_dir: Path = PROJECT_DIR / "frontend" / "dist") -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Kotobit", version=VERSION, lifespan=lifespan)
    app.add_middleware(StudyJsonCompression)
    @app.exception_handler(MediaCapacityError)
    async def insufficient_media_storage(request: Request, exc: MediaCapacityError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=507)

    if settings.APP_ENV == "development":
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    for module in (auth, admin, decks, words, review, tts, nlp, ai, packs, private_series, reading, arcade, beacon, notebook):
        app.include_router(module.router, prefix="/api")

    @app.get("/api/health")
    def health(conn: Db) -> Health:
        counts = conn.execute("SELECT (SELECT count(*) FROM words WHERE owner_user_id IS NULL), "
                              "(SELECT count(*) FROM decks WHERE owner_user_id IS NULL)").fetchone()
        return Health(status="ok", version=VERSION, db_words=counts[0], db_decks=counts[1],
                      llm_configured=settings.llm_configured, auth_enabled=True)

    app.mount("/media", MediaFiles(directory=settings.DATA_DIR / "media", check_dir=False), name="media")
    if (frontend_dir / "index.html").is_file():
        app.mount("/", FrontendFiles(directory=frontend_dir), name="frontend")
    return app


app = create_app()
