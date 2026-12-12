import sqlite3
from collections.abc import Awaitable, Callable
from typing import Annotated, Literal

from anyio import CancelScope
from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Response, UploadFile
from pydantic import BaseModel, Field, StringConstraints, field_validator
from starlette.concurrency import run_in_threadpool

from .. import ai_history, llm
from ..auth import User, check_and_record_ai_quota, finish_ai_usage, get_current_user, require_permission
from ..catalog import VISIBLE_WORD, JsonObject, visible_word
from ..schemas import MAX_SQLITE_INTEGER, Lang, LongText, Mnemonic, ShortText, TranslationOptions
from . import Db, PageLimit, PageOffset

router = APIRouter(prefix="/ai", tags=["ai"])

TargetLanguage = Literal["zh", "en", "ja"]
WordId = Annotated[int, Field(strict=True, gt=0, le=MAX_SQLITE_INTEGER)]
IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
MAX_IMAGE_BYTES = 8 * 1024**2
MAX_THUMBNAIL_BYTES = 300 * 1024
THUMBNAIL_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
Translator = Annotated[User, Depends(require_permission("ai.translate"))]
VisionUser = Annotated[User, Depends(require_permission("ai.vision"))]
CorrectionUser = Annotated[User, Depends(require_permission("ai.correct"))]
StoryUser = Annotated[User, Depends(require_permission("ai.story"))]
MnemonicReader = Annotated[User, Depends(require_permission("vocab.read"))]
HistoryUser = Annotated[User, Depends(get_current_user)]
HistoryId = Annotated[int, Path(gt=0, le=MAX_SQLITE_INTEGER)]


class TranslateRequest(TranslationOptions):
    expected_user_id: int | None = Field(default=None, strict=True, gt=0, le=MAX_SQLITE_INTEGER)
    text: LongText
    target_lang: TargetLanguage = "zh"
    include_vocab: bool = True


class DocumentTranslationRequest(TranslationOptions):
    expected_user_id: int = Field(strict=True, gt=0, le=MAX_SQLITE_INTEGER)
    target_lang: TargetLanguage
    segments: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2800)]] = Field(
        min_length=1, max_length=24,
    )

    @field_validator("segments")
    @classmethod
    def bounded(cls, segments: list[str]) -> list[str]:
        if sum(map(len, segments)) > 2800 or any("\x00" in text for text in segments):
            raise ValueError("Invalid document batch")
        return segments


class CorrectRequest(BaseModel):
    text: LongText
    lang: Lang
    context: ShortText = "daily"


class MicroStoryRequest(BaseModel):
    word_ids: list[WordId] = Field(min_length=1, max_length=15)
    lang: Lang | None = None
    level: ShortText = "intermediate"


class HistoryPatch(BaseModel):
    starred: bool


class MnemonicRequest(BaseModel):
    word_id: WordId
    force: bool = False


class MnemonicResponse(BaseModel):
    word_id: int
    cached: bool
    mnemonic: Mnemonic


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
    if payload.expected_user_id is not None and payload.expected_user_id != user.id:
        raise HTTPException(409, "Translation account changed")
    result = await _from_llm(
        conn, user, "translate", lambda: llm.translate_text(
            payload.text, payload.target_lang, payload.include_vocab, context=payload.context, style=payload.style,
        ),
    )
    stored = dict(result, translation_options=payload.model_dump(include={"context", "style"}))
    await run_in_threadpool(ai_history.record, conn, user.id, "translate", payload.text, payload.target_lang, stored)
    return result


@router.post("/translate-document")
async def translate_document(
    payload: DocumentTranslationRequest, conn: Db, user: Translator, response: Response,
) -> dict[str, list[str]]:
    if user.id != payload.expected_user_id:
        raise HTTPException(409, "Translation account changed")
    response.headers["Cache-Control"] = "private, no-store"
    # A document is not a history entry. Only the ordinary usage reservation is persisted.
    output = await _from_llm(
        conn, user, "translate", lambda: llm.translate_document(
            payload.segments, payload.target_lang, context=payload.context, style=payload.style,
        ),
    )
    return {"translations": output}


@router.post("/translate-document-image")
async def translate_document_image(
    image: Annotated[UploadFile, File()], target_lang: Annotated[TargetLanguage, Form()],
    expected_user_id: Annotated[int, Form(gt=0)], conn: Db, user: VisionUser, response: Response,
) -> dict[str, str]:
    if "ai.translate" not in user.permissions:
        raise HTTPException(403, "Permission denied")
    if user.id != expected_user_id:
        raise HTTPException(409, "Translation account changed")
    data = await image.read(2 * 1024**2 + 1)
    if len(data) > 2 * 1024**2:
        raise HTTPException(413, "选区太大，请缩小选区。")
    if image.content_type != "image/jpeg" or not data.startswith(b"\xff\xd8\xff"):
        raise HTTPException(400, "无效的选区图片。")
    response.headers["Cache-Control"] = "private, no-store"

    async def read_crop() -> dict[str, str]:
        result = await llm.translate_image(data, "image/jpeg", target_lang)
        source, translated = result["original_text"].strip(), result["translation"].strip()
        if not source or not translated or len(translated) > 8000 or "\x00" in translated:
            raise llm.LLMUpstreamError("未识别到完整文字，请调整选区。")
        return {"original_text": source, "translation": translated}

    return await _from_llm(conn, user, "vision", read_crop)


async def _read_thumbnail(upload: UploadFile) -> tuple[bytes, str]:
    extension = THUMBNAIL_EXTENSIONS.get(upload.content_type or "")
    if extension is None:
        raise HTTPException(400, "Thumbnail must be PNG, JPEG, or WebP")
    if upload.size is not None and upload.size > MAX_THUMBNAIL_BYTES:
        raise HTTPException(413, "Thumbnail exceeds 300 KiB")
    data = await upload.read(MAX_THUMBNAIL_BYTES + 1)
    if len(data) > MAX_THUMBNAIL_BYTES:
        raise HTTPException(413, "Thumbnail exceeds 300 KiB")
    matches_type = {
        "png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpg": data.startswith(b"\xff\xd8\xff"),
        "webp": data.startswith(b"RIFF") and data[8:12] == b"WEBP",
    }
    if not matches_type[extension]:
        raise HTTPException(400, "Thumbnail does not match its image format")
    return data, extension


@router.post("/translate-image")
async def translate_image(
    image: Annotated[UploadFile, File()], conn: Db, user: VisionUser,
    target_lang: Annotated[TargetLanguage, Form()] = "zh",
    thumbnail: Annotated[UploadFile | None, File()] = None,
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
    thumbnail_data = await _read_thumbnail(thumbnail) if thumbnail is not None else None
    result = await _from_llm(conn, user, "vision", lambda: llm.translate_image(data, mime_type, target_lang))
    await run_in_threadpool(ai_history.record, conn, user.id, "image", result["original_text"], target_lang,
                            result, thumbnail_data)
    return result


@router.post("/correct")
async def correct(payload: CorrectRequest, conn: Db, user: CorrectionUser) -> llm.Correction:
    result = await _from_llm(conn, user, "correct",
                             lambda: llm.correct_expression(payload.text, payload.lang, payload.context))
    await run_in_threadpool(ai_history.record, conn, user.id, "correct", payload.text, payload.lang, result)
    return result


@router.get("/history")
def list_history(
    conn: Db, user: HistoryUser, kind: ai_history.HistoryKind | None = None, q: str = "",
    starred: bool | None = None, limit: PageLimit = 50, offset: PageOffset = 0,
) -> ai_history.HistoryPage:
    return ai_history.list_entries(conn, user.id, kind=kind, query=q, starred=starred, limit=limit, offset=offset)


@router.patch("/history/{history_id}")
def star_history(history_id: HistoryId, payload: HistoryPatch, conn: Db, user: HistoryUser) -> ai_history.HistoryItem:
    item = ai_history.set_starred(conn, user.id, history_id, payload.starred)
    if item is None:
        raise HTTPException(404, "History entry not found")
    return item


@router.delete("/history/{history_id}", status_code=204)
def delete_history(history_id: HistoryId, conn: Db, user: HistoryUser) -> Response:
    if not ai_history.delete_entry(conn, user.id, history_id):
        raise HTTPException(404, "History entry not found")
    return Response(status_code=204)


@router.delete("/history", status_code=204)
def clear_history(conn: Db, user: HistoryUser, include_starred: bool = False) -> Response:
    ai_history.clear_entries(conn, user.id, include_starred)
    return Response(status_code=204)


def _story_words(conn: sqlite3.Connection, ids: list[WordId], user_id: int) -> list[JsonObject]:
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


def _save_mnemonic(conn: sqlite3.Connection, word_id: int, user_id: int, mnemonic: Mnemonic) -> None:
    with conn:
        updated = conn.execute(f"UPDATE words AS w SET mnemonic_json = ? WHERE w.id = ? AND {VISIBLE_WORD}",
                               (mnemonic.model_dump_json(), word_id, user_id))
        if updated.rowcount == 0:
            raise HTTPException(404, "Word not found")


@router.post("/mnemonic")
async def mnemonic_card(payload: MnemonicRequest, conn: Db, user: MnemonicReader) -> MnemonicResponse:
    word = await run_in_threadpool(visible_word, conn, payload.word_id, user.id)
    if word is None:
        raise HTTPException(404, "Word not found")
    if not payload.force and word["mnemonic_json"]:
        return MnemonicResponse(word_id=payload.word_id, cached=True,
                                mnemonic=Mnemonic.model_validate_json(word["mnemonic_json"]))
    if payload.force and word["owner_user_id"] is None and not user.can_admin:
        raise HTTPException(403, "Only admins can regenerate public mnemonics")
    mnemonic = await _from_llm(conn, user, "mnemonic", lambda: llm.generate_mnemonic(dict(word)))
    await run_in_threadpool(_save_mnemonic, conn, payload.word_id, user.id, mnemonic)
    return MnemonicResponse(word_id=payload.word_id, cached=False, mnemonic=mnemonic)
