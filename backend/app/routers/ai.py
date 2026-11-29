import sqlite3
from collections.abc import Awaitable
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .. import llm
from ..catalog import JsonObject
from ..schemas import MAX_SQLITE_INTEGER, Lang, LongText, ShortText
from . import Db

router = APIRouter(prefix="/ai", tags=["ai"])

TargetLanguage = Literal["zh", "en", "ja"]
StoryWordId = Annotated[int, Field(strict=True, gt=0, le=MAX_SQLITE_INTEGER)]
IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
MAX_IMAGE_BYTES = 8 * 1024**2


class TranslateRequest(BaseModel):
    text: LongText
    target_lang: TargetLanguage = "zh"
    include_vocab: bool = True


class CorrectRequest(BaseModel):
    text: LongText
    lang: Lang
    context: ShortText = "daily"


class MicroStoryRequest(BaseModel):
    word_ids: list[StoryWordId] = Field(min_length=1, max_length=15)
    lang: Lang | None = None
    level: ShortText = "intermediate"


async def _from_llm[Result](work: Awaitable[Result]) -> Result:
    try:
        return await work
    except llm.LLMNotConfiguredError as exc:
        raise HTTPException(503, str(exc)) from exc
    except llm.LLMUpstreamError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/translate")
async def translate(payload: TranslateRequest) -> llm.Translation:
    return await _from_llm(llm.translate_text(payload.text, payload.target_lang, payload.include_vocab))


@router.post("/translate-image")
async def translate_image(
    image: Annotated[UploadFile, File()], target_lang: Annotated[TargetLanguage, Form()] = "zh",
) -> llm.ImageTranslation:
    mime_type = image.content_type
    if mime_type is None or mime_type not in IMAGE_TYPES:
        raise HTTPException(400, "Image must be PNG, JPEG, WebP, or GIF")
    if image.size is not None and image.size > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image exceeds 8 MiB")
    data = await image.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image exceeds 8 MiB")
    if not data:
        raise HTTPException(400, "Image is empty")
    return await _from_llm(llm.translate_image(data, mime_type, target_lang))


@router.post("/correct")
async def correct(payload: CorrectRequest) -> llm.Correction:
    return await _from_llm(llm.correct_expression(payload.text, payload.lang, payload.context))


def _story_words(conn: sqlite3.Connection, ids: list[StoryWordId]) -> list[JsonObject]:
    unique_ids = list(dict.fromkeys(ids))
    placeholders = ",".join("?" for _ in unique_ids)
    rows = {row["id"]: dict(row) for row in conn.execute(
        f"SELECT id, lang, text, reading, meaning_zh FROM words WHERE id IN ({placeholders})", unique_ids,
    )}
    if len(rows) != len(unique_ids):
        raise HTTPException(404, "One or more words were not found")
    words = [rows[word_id] for word_id in unique_ids]
    for word in words:
        word.pop("id")
    return words


@router.post("/micro-story")
async def micro_story(payload: MicroStoryRequest, conn: Db) -> llm.MicroStory:
    words = await run_in_threadpool(_story_words, conn, payload.word_ids)
    lang = payload.lang or words[0]["lang"]
    if any(word["lang"] != lang for word in words):
        raise HTTPException(422, "All words must have the same language and match lang if specified")
    return await _from_llm(llm.generate_micro_story(words, lang, payload.level))
