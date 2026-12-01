"""Read the curated, locally hosted episode manifests installed alongside their media."""

from os import fstat
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, TypeAdapter, model_validator

from .schemas import LongText, ShortText, Slug

HttpsLink = Annotated[str, StringConstraints(pattern=r"^https://", max_length=2000)]


CaptionFile = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.vtt$")]


class EpisodeCue(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    sentence: LongText
    translation_zh: LongText
    words: list[ShortText] = Field(min_length=1)


class EpisodeLesson(BaseModel):
    id: int
    title: str


class LearningEpisode(BaseModel):
    lessons: list[EpisodeLesson] | None = None
    id: Slug
    title: ShortText
    video: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+\.mp4$")]
    poster: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+\.jpe?g$")]
    captions: CaptionFile
    caption_revision: str | None = None
    cue_style: Literal["dialogue", "narration"] | None = None
    caption_scope: Literal["full", "verified"] | None = None
    japanese_captions: CaptionFile | None = None
    chinese_captions: CaptionFile | None = None
    duration_ms: int = Field(gt=0)
    source_url: HttpsLink
    credits_url: HttpsLink
    license_url: HttpsLink
    attribution: str
    cues: list[EpisodeCue]

    @model_validator(mode="after")
    def valid_cues(self) -> Self:
        if any(not cue.start_ms < cue.end_ms <= self.duration_ms for cue in self.cues):
            raise ValueError("Cue outside episode")
        return self


EPISODES = TypeAdapter(list[LearningEpisode])


def installed_episodes(folder: Path) -> list[LearningEpisode]:
    manifest = folder / "episodes.json"
    if not manifest.is_file():
        return []
    with manifest.open("rb") as file:
        revision = format(fstat(file.fileno()).st_mtime_ns, "x")
        episodes = EPISODES.validate_json(file.read())
    available = []
    for episode in episodes:
        if all((folder / name).is_file() for name in (episode.video, episode.poster, episode.captions)):
            if episode.japanese_captions and not (folder / episode.japanese_captions).is_file():
                episode.japanese_captions = None
            if episode.chinese_captions and not (folder / episode.chinese_captions).is_file():
                episode.chinese_captions = None
            episode.caption_revision = revision
            available.append(episode)
    return available
