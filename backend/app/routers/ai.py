import sqlite3
from collections.abc import Awaitable, Callable
from typing import Annotated, Literal

from anyio import CancelScope
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .. import llm
from ..auth import User, check_and_record_ai_quota, finish_ai_usage, require_permission
from ..catalog import VISIBLE_WORD, JsonObject
from ..schemas import MAX_SQLITE_INTEGER, Lang, LongText, ShortText
from . import Db

router = APIRouter(prefix="/ai", tags=["ai"])

TargetLanguage = Literal["zh", "en", "ja"]
StoryWordId = Annotated[int, Field(strict=True, gt=0, le=MAX_SQLITE_INTEGER)]
IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
MAX_IMAGE_BYTES = 8 * 1024**2
Translator = Annotated[User, Depends(require_permission("ai.translate"))]
VisionUser = Annotated[User, Depends(require_permission("ai.vision"))]
CorrectionUser = Annotated[User, Depends(require_permission("ai.correct"))]
StoryUser = Annotated[User, Depends(require_permission("ai.story"))]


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


async def _from_llm[Result](
    conn: sqlite3.Connection, user: User, feature: str, work: Callable[[], Awaitable[Result]],
) -> Result:
    reservation = await run_in_threadpool(check_and_record_ai_quota, conn, user, feature)
    successful = False
    try:
        result = await work()
        successful = True
        return result
    except llm.LLMNotConfiguredError as exc:
        raise HTTPException(503, str(exc)) from exc
    except llm.LLMUpstreamError as exc:
        raise HTTPException(502, str(exc)) from exc
    finally:
        with CancelScope(shield=True):
            await run_in_threadpool(finish_ai_usage, conn, reservation, successful=successful)


@router.post("/translate")
async def translate(payload: TranslateRequest, conn: Db, user: Translator) -> llm.Translation:
    return await _from_llm(conn, user, "translate",
                           lambda: llm.translate_text(payload.text, payload.target_lang, payload.include_vocab))


@router.post("/translate-image")
async def translate_image(
    image: Annotated[UploadFile, File()], conn: Db, user: VisionUser,
    target_lang: Annotated[TargetLanguage, Form()] = "zh",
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
    return await _from_llm(conn, user, "vision", lambda: llm.translate_image(data, mime_type, target_lang))


@router.post("/correct")
async def correct(payload: CorrectRequest, conn: Db, user: CorrectionUser) -> llm.Correction:
    return await _from_llm(conn, user, "correct",
                           lambda: llm.correct_expression(payload.text, payload.lang, payload.context))


def _story_words(conn: sqlite3.Connection, ids: list[StoryWordId], user_id: int) -> list[JsonObject]:
    unique_ids = list(dict.fromkeys(ids))
    placeholders = ",".join("?" for _ in unique_ids)
    rows = {row["id"]: dict(row) for row in conn.execute(
        f"SELECT id, lang, text, reading, meaning_zh FROM words w WHERE id IN ({placeholders}) AND {VISIBLE_WORD}",
        (*unique_ids, user_id),
    )}
    if len(rows) != len(unique_ids):
        raise HTTPException(404, "One or more words were not found")
    words = [rows[word_id] for word_id in unique_ids]
    for word in words:
        word.pop("id")
    return words


@router.post("/micro-story")
async def micro_story(payload: MicroStoryRequest, conn: Db, user: StoryUser) -> llm.MicroStory:
    words = await run_in_threadpool(_story_words, conn, payload.word_ids, user.id)
    lang = payload.lang or words[0]["lang"]
    if any(word["lang"] != lang for word in words):
        raise HTTPException(422, "All words must have the same language and match lang if specified")
    return await _from_llm(conn, user, "story", lambda: llm.generate_micro_story(words, lang, payload.level))
