from datetime import date, datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Lang = Literal["en", "ja"]
TranslationStyle = Literal["natural", "literal"]
ReadingStyle = Literal["dialogue", "anime_dialogue", "story", "daily_article"]
ReadingLength = Literal["short", "medium", "long", "extra_long"]
ReadingSourceKind = Literal["ai", "curated", "custom"]
ReadingQuestionType = Literal["cloze", "vocab_context", "comprehension", "true_false"]
READING_QUESTION_TYPES: tuple[ReadingQuestionType, ...] = ("cloze", "vocab_context", "comprehension", "true_false")
READING_TRUE_FALSE_OPTIONS = ("正确 (True)", "错误 (False)")
DeckLang = Literal["en", "ja", "mixed"]
Category = Literal["basic", "anime", "drama", "real_life", "custom"]
SourceType = Literal["text", "anime", "drama", "real_life", "ai"]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=120)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
MAX_SQLITE_INTEGER = 2**63 - 1
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{6,20}$")]
Password = Annotated[str, StringConstraints(min_length=6, max_length=128)]
DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
DailyQuota = Annotated[int, Field(strict=True, ge=-1, le=MAX_SQLITE_INTEGER)]
PermissionKey = Literal[
    "vocab.read", "vocab.write", "review.use", "ai.translate", "ai.vision", "ai.correct", "ai.story",
    "packs.import", "admin.access",
]


class TranslationOptions(BaseModel):
    context: Annotated[str, StringConstraints(strip_whitespace=True, max_length=800)] = ""
    style: TranslationStyle = "natural"


class Credentials(BaseModel):
    phone: Phone
    password: str


class RegisterRequest(Credentials):
    password: Password
    display_name: DisplayName = ""


class UserMe(BaseModel):
    id: int
    phone: str
    display_name: str
    role_id: str
    role_name: str
    permissions: list[PermissionKey]
    daily_ai_quota: int
    ai_used_today: int
    is_active: bool
    personal_deck_id: str
    created_at: datetime


class RoleDetail(BaseModel):
    id: str
    name: str
    description: str
    permissions: list[PermissionKey]
    daily_ai_quota: int
    is_system: bool
    user_count: int


class RolePatch(BaseModel):
    name: ShortText = ""
    description: str = ""
    permissions: list[PermissionKey] = Field(default_factory=list)
    daily_ai_quota: DailyQuota = 0


class RoleCreate(RolePatch):
    id: Slug
    name: ShortText


class AdminUserCreate(RegisterRequest):
    role_id: Slug = "user"
    permissions_override: list[PermissionKey] | None = None
    daily_ai_quota_override: DailyQuota | None = None


class AdminUserPatch(BaseModel):
    display_name: DisplayName = ""
    role_id: Slug = "user"
    permissions_override: list[PermissionKey] | None = None
    daily_ai_quota_override: DailyQuota | None = None
    is_active: bool = True
    password: Password = ""


class AdminUserDetail(BaseModel):
    id: int
    phone: str
    display_name: str
    role_id: str
    role_name: str
    role_permissions: list[PermissionKey]
    permissions_override: list[PermissionKey] | None
    effective_permissions: list[PermissionKey]
    role_daily_ai_quota: int
    daily_ai_quota_override: int | None
    effective_daily_ai_quota: int
    ai_used_today: int
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None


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


class ReviewWordRequest(BaseModel):
    expected_user_id: int | None = Field(default=None, strict=True, gt=0, le=MAX_SQLITE_INTEGER)
    word_id: int = Field(strict=True, gt=0, le=MAX_SQLITE_INTEGER)


class ReviewSubmit(ReviewWordRequest):
    rating: int = Field(strict=True, ge=1, le=4)
    request_id: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")


class ReadingSegment(BaseModel):
    model_config = ConfigDict(strict=True)

    index: int = Field(ge=0)
    speaker: str
    voice_gender: Literal["female", "male"]
    text: str = Field(min_length=1, max_length=580)
    translation_zh: str
    start_ms: int | None = Field(default=None, ge=0, le=MAX_SQLITE_INTEGER, exclude_if=lambda value: value is None)
    end_ms: int | None = Field(default=None, gt=0, le=MAX_SQLITE_INTEGER, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def validate_timing(self) -> Self:
        if self.start_ms is None and self.end_ms is None:
            return self
        if self.start_ms is None or self.end_ms is None or self.end_ms <= self.start_ms:
            raise ValueError("A timed segment requires both start_ms and a later end_ms")
        return self


class ReadingQuestion(BaseModel):
    model_config = ConfigDict(strict=True)

    id: ShortText
    type: ReadingQuestionType
    prompt: LongText
    segment_index: int | None = Field(ge=0)
    target_word: str
    options: list[ShortText] = Field(min_length=2, max_length=4)
    answer_index: int = Field(ge=0)
    explanation_zh: str

    @model_validator(mode="after")
    def validate_choices(self) -> Self:
        if self.type == "true_false":
            if tuple(self.options) != READING_TRUE_FALSE_OPTIONS:
                raise ValueError("True/false questions must have the standard options")
        elif len(set(self.options)) != 4:
            raise ValueError("Multiple-choice questions must have four distinct options")
        if self.answer_index >= len(self.options):
            raise ValueError("answer_index must refer to an option")
        return self


class ReadingTargetWord(BaseModel):
    word_id: int = Field(strict=True, gt=0, le=MAX_SQLITE_INTEGER)
    text: str
    reading: str
    meaning_zh: str


class ReadingGenerateRequest(BaseModel):
    lang: Lang
    deck_id: str | None = None
    selection_mode: Literal["smart", "deck_random", "range", "custom"] = "smart"
    word_count: int = Field(default=8, strict=True, ge=4, le=12)
    range_start: int = Field(default=0, strict=True, ge=0, le=MAX_SQLITE_INTEGER)
    range_end: int = Field(default=50, strict=True, ge=1, le=MAX_SQLITE_INTEGER)
    word_ids: list[Annotated[int, Field(strict=True, gt=0, le=MAX_SQLITE_INTEGER)]] | None = Field(
        default=None, max_length=12,
    )
    style: ReadingStyle = "dialogue"
    length: ReadingLength = "medium"
    difficulty: ShortText = "intermediate"
    topic: str = Field(default="", max_length=120)
    question_types: list[ReadingQuestionType] = Field(
        default_factory=lambda: list(READING_QUESTION_TYPES), min_length=1, max_length=4,
    )
    question_count: int = Field(default=5, strict=True, ge=3, le=8)

    @model_validator(mode="after")
    def validate_selection(self) -> Self:
        if self.selection_mode == "range" and self.range_start >= self.range_end:
            raise ValueError("range_end must be greater than range_start")
        if self.selection_mode == "custom":
            ids = self.word_ids or []
            if len(ids) < 4 or len(ids) != len(set(ids)):
                raise ValueError("custom selection requires 4 to 12 distinct word_ids")
        self.question_types = list(dict.fromkeys(self.question_types))
        return self


class ReadingImportTextRequest(BaseModel):
    lang: Lang
    title: ShortText
    title_zh: str = ""
    text: Annotated[str, StringConstraints(min_length=20, max_length=12000)]
    source_label: str = "自定义文本"
    style: ReadingStyle = "daily_article"


class ReadingGenerateQuestionsRequest(BaseModel):
    question_types: list[ReadingQuestionType] = Field(
        default_factory=lambda: list(READING_QUESTION_TYPES), min_length=1, max_length=4,
    )
    question_count: int = Field(default=5, strict=True, ge=3, le=8)


class ReadingSubmitRequest(BaseModel):
    expected_revision: int | None = Field(default=None, strict=True, ge=1, le=MAX_SQLITE_INTEGER)
    answers: dict[str, Annotated[int, Field(strict=True, ge=0)]]


class ReadingPatchRequest(BaseModel):
    is_public: bool = Field(strict=True)


class ReadingPassageBody(BaseModel):
    model_config = ConfigDict(strict=True)

    title: ShortText
    title_zh: str
    segments: list[ReadingSegment] = Field(min_length=1)


class ReadingQuestions(BaseModel):
    model_config = ConfigDict(strict=True)

    questions: list[ReadingQuestion] = Field(min_length=3, max_length=8)


class ReadingContent(ReadingQuestions, ReadingPassageBody):
    pass


class ReadingEpisodeWindow(BaseModel):
    episode_id: Slug
    start_ms: int = Field(strict=True, ge=0, le=MAX_SQLITE_INTEGER)
    end_ms: int = Field(strict=True, gt=0, le=MAX_SQLITE_INTEGER)

    @model_validator(mode="after")
    def valid_window(self) -> Self:
        if self.end_ms <= self.start_ms:
            raise ValueError("A video lesson must end after its start")
        return self


class ReadingPassageSummary(BaseModel):
    has_episode: bool = False
    id: int
    user_id: int
    lang: Lang
    deck_id: str
    deck_name: str
    style: ReadingStyle
    length: ReadingLength = "short"
    source_kind: ReadingSourceKind = "ai"
    source_label: str = ""
    difficulty: str
    topic: str
    title: str
    title_zh: str
    target_words: list[ReadingTargetWord]
    target_word_count: int
    question_count: int
    last_score: int | None
    last_total: int | None
    is_public: bool
    created_at: datetime
    updated_at: datetime


class ReadingPassageDetail(ReadingPassageSummary):
    quiz_revision: int = 1
    episode_window: ReadingEpisodeWindow | None = None
    target_word_ids: list[int]
    segments: list[ReadingSegment]
    questions: list[ReadingQuestion]
    last_answers: dict[str, int] | None


class ReadingPassagePage(BaseModel):
    items: list[ReadingPassageSummary]
    total: int


class ReadingQuestionResult(BaseModel):
    question_id: str
    chosen_index: int | None
    correct_index: int
    is_correct: bool
    explanation_zh: str


class ReadingSubmitResult(BaseModel):
    passage_id: int
    score: int
    total: int
    results: list[ReadingQuestionResult]


class ReviewState(BaseModel):
    state: int
    stability: float
    difficulty: float
    reps: int
    lapses: int
    last_review_at: datetime | None
    due_at: datetime


class DeckProgress(BaseModel):
    deck_id: str
    name: str
    lang: DeckLang
    category: Category
    total_words: int
    mastered_count: int
    learning_count: int
    new_count: int
    due_count: int
    estimated_days_left: int


class StudyPlanPatch(BaseModel):
    expected_user_id: int | None = Field(default=None, strict=True, gt=0, le=MAX_SQLITE_INTEGER)
    active_deck_id: str | None = Field(default=None, max_length=120)
    daily_new_goal: int | None = Field(default=None, strict=True, ge=1, le=200)
    daily_review_goal: int | None = Field(default=None, strict=True, ge=5, le=500)


class StudyPlanDetail(BaseModel):
    active_deck_id: str
    daily_new_goal: int
    daily_review_goal: int
    today_reviewed: int
    today_new_learned: int
    due_count: int
    active_deck: DeckProgress | None


class StudyPostcard(BaseModel):
    day: date
    ids: list[int]
    count: int


class ForecastDay(BaseModel):
    day: date
    ja: int = 0
    en: int = 0


class ReviewForecast(BaseModel):
    due_now: int
    next_due_at: datetime | None
    days: list[ForecastDay]


class StudyJournal(BaseModel):
    forecast: ReviewForecast
    book_forecast: ReviewForecast | None
    study_date: date
    expires_in: int
    plan: StudyPlanDetail
    next_count: int
    week: list[int]
    streak: int
    cards: list[StudyPostcard]
    card_count: int
    recovery_ids: list[int]


class ReviewHeatmapDay(BaseModel):
    date: str
    count: int


class ReviewAnalyticsTotals(BaseModel):
    total_mastered: int
    total_learning: int
    total_mistakes: int
    total_reviews_period: int
    streak: int
    retention_rate: float


class ReviewAnalytics(BaseModel):
    through_date: date
    heatmap: list[ReviewHeatmapDay]
    deck_progress: list[DeckProgress]
    totals: ReviewAnalyticsTotals


class ExampleDetail(ExampleCreate):
    id: int
    word_id: int
    lang: Lang
    created_at: datetime
    media_id: str | None
    audio_url: str | None
    image_url: str | None
    video_url: str | None
    duration_ms: int | None
    mime_audio: str | None


class SceneWord(BaseModel):
    word_id: int
    text: str
    reading: str
    example_id: int


class SceneItem(BaseModel):
    example: ExampleDetail
    words: list[SceneWord]


class ScenePage(BaseModel):
    items: list[SceneItem]
    total: int
    limit: int
    offset: int


class ExampleSearchHit(ExampleDetail):
    review_state: ReviewState


class MnemonicConfusable(BaseModel):
    word: str
    diff: str


class Mnemonic(BaseModel):
    hook: str
    breakdown: str
    confusable: list[MnemonicConfusable]
    tip: str


DictionaryId = Literal["zhwiktionary", "ecdict"]
DictionaryMatch = Literal["headword", "form", "lemma", "reading"]


class DictionaryCredit(BaseModel):
    attribution: str
    url: str
    license: str
    license_url: str
    dataset: str

    def note(self) -> str:
        return f"{self.attribution} · {self.url} · {self.license}（{self.license_url}）· {self.dataset}"


class DictionarySense(BaseModel):
    pos: str
    gloss: str


class DictionaryEntry(BaseModel):
    source_id: DictionaryId
    id: int
    lang: Lang
    headword: str
    reading: str
    senses: list[DictionarySense]
    credit: DictionaryCredit
    fingerprint: str
    match: DictionaryMatch
    different_reading: bool = False


class DictionarySave(BaseModel):
    source_id: DictionaryId
    entry_id: int = Field(strict=True, gt=0, le=MAX_SQLITE_INTEGER)
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected_user_id: int = Field(strict=True, gt=0, le=MAX_SQLITE_INTEGER)


class WordDetail(WordInput):
    dictionary_credit: DictionaryCredit | None = None
    is_public: bool
    id: int
    created_at: datetime
    updated_at: datetime
    deck_ids: list[str]
    examples: list[ExampleDetail]
    review_state: ReviewState
    mnemonic: Mnemonic | None = None


class WordSummary(BaseModel):
    id: int
    lang: Lang
    text: str
    reading: str
    pitch_or_pos: str
    meaning_zh: str


class WordLookupResult(BaseModel):
    dictionary_entries: list[DictionaryEntry] = Field(default_factory=list)
    found: bool
    word: WordDetail | None
    in_saved_deck: bool
    candidates: list[WordSummary]


class MasteryBatchRequest(BaseModel):
    lang: Lang
    terms: list[str] = Field(max_length=400)

    @model_validator(mode="after")
    def deduplicate_terms(self) -> Self:
        self.terms = list(dict.fromkeys(self.terms))
        return self


MasteryStatus = Literal["mastered", "learning", "new"]


class MasteryBatchResponse(BaseModel):
    statuses: dict[str, MasteryStatus]
    word_ids: dict[str, int]


class WordSaveResult(BaseModel):
    word_id: int
    saved: bool
    deck_id: str


class WordPage(BaseModel):
    items: list[WordDetail]
    total: int
    limit: int
    offset: int


class MistakeWord(WordDetail):
    wrong_count: int
    last_wrong_at: str | None


class MistakePage(BaseModel):
    items: list[MistakeWord]
    total: int
    limit: int
    offset: int


class ReviewCard(WordDetail):
    interval_previews: dict[int, str]


class QuizDistractor(BaseModel):
    word_id: int
    text: str
    reading: str
    meaning_zh: str


class QuizVideoCue(BaseModel):
    youtube_id: str | None = None
    bvid: str | None = None
    title: str
    source_url: str
    start: int
    end: int
    kind: Literal["spoken", "onscreen"] | None = None


class QuizCard(ReviewCard):
    distractors: list[QuizDistractor]
    video_cue: QuizVideoCue | None = None


class TextRequest(BaseModel):
    text: Annotated[str, StringConstraints(min_length=1, max_length=5000)]
    lang: Lang


class SpeechRequest(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    lang: Lang
    voice: ShortText | None = None
