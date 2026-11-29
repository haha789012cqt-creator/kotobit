from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

Lang = Literal["en", "ja"]
DeckLang = Literal["en", "ja", "mixed"]
Category = Literal["basic", "anime", "drama", "real_life", "custom"]
SourceType = Literal["text", "anime", "drama", "real_life", "ai"]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=120)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
MAX_SQLITE_INTEGER = 2**63 - 1


class DeckCreate(BaseModel):
    id: Slug
    name: ShortText
    description: str = ""
    lang: DeckLang = "mixed"
    cover_image: str = ""
    meta: dict[str, Any] = Field(default_factory=dict)


class ExampleCreate(BaseModel):
    sentence: LongText
    translation_zh: LongText
    source_type: SourceType = "real_life"
    reading_sentence: str = ""
    source_title: str = ""
    source_meta: dict[str, Any] = Field(default_factory=dict)
    external_key: str = ""


class WordPatch(BaseModel):
    lang: Lang = "en"
    text: ShortText = Field(default="", description="Omit to preserve the current headword")
    meaning_zh: LongText = Field(default="", description="Omit to preserve the current meaning")
    reading: str = ""
    pitch_or_pos: str = ""
    meaning_en: str = ""
    register_tag: str = ""
    notes: str = ""
    tags: list[str] = Field(default_factory=list)


class WordInput(WordPatch):
    lang: Lang
    text: ShortText
    meaning_zh: LongText


class WordCreate(WordInput):
    deck_id: Slug | None = None
    example: ExampleCreate | None = None


class ReviewSubmit(BaseModel):
    word_id: int = Field(strict=True, gt=0, le=MAX_SQLITE_INTEGER)
    rating: int = Field(strict=True, ge=1, le=4)


class ReviewState(BaseModel):
    state: int
    stability: float
    difficulty: float
    reps: int
    lapses: int
    last_review_at: datetime | None
    due_at: datetime


class ExampleDetail(ExampleCreate):
    id: int
    word_id: int
    lang: Lang
    created_at: datetime
    media_id: str | None
    audio_url: str | None
    image_url: str | None
    duration_ms: int | None
    mime_audio: str | None


class WordDetail(WordInput):
    id: int
    created_at: datetime
    updated_at: datetime
    deck_ids: list[str]
    examples: list[ExampleDetail]
    review_state: ReviewState


class WordPage(BaseModel):
    items: list[WordDetail]
    total: int
    limit: int
    offset: int


class ReviewCard(WordDetail):
    interval_previews: dict[int, str]


class TextRequest(BaseModel):
    text: Annotated[str, StringConstraints(min_length=1, max_length=5000)]
    lang: Lang


class SpeechRequest(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    lang: Lang
    voice: ShortText | None = None
