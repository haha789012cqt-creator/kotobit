#!/usr/bin/env python3
"""Build a Kotobit content pack from a local video and SRT subtitles."""

import argparse
import hashlib
import html
import json
import re
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

TIMECODE = r"\d{2,}:\d{2}:\d{2}[,.]\d{3}"
CUE_TIME = re.compile(rf"^({TIMECODE})\s+-->\s+({TIMECODE})(?:\s+.*)?$")
SRT_TAG = re.compile(r"</?(?:b|i|u|font)(?:\s+[^<>]*)?>", re.IGNORECASE)
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MAX_ZIP_BYTES = 50 * 1024**2
MAX_UNCOMPRESSED_BYTES = 60 * 1024**2
MAX_MATCHED_CUES = (2000 - 1) // 2
WORD_FIELDS = ("reading", "pitch_or_pos", "meaning_en", "register_tag", "notes")


@dataclass(frozen=True)
class Cue:
    start_ms: int
    end_ms: int
    text: str


@dataclass
class Target:
    match: re.Pattern[str]
    fields: dict[str, Any]
    examples: list[dict[str, Any]] = field(default_factory=list)


class Options(argparse.Namespace):
    video: Path
    srt: Path
    zh_srt: Path | None
    words: Path
    lang: str
    deck_id: str
    deck_name: str
    category: str
    source_title: str | None
    output: Path


def _milliseconds(timestamp: str) -> int:
    hours, minutes, seconds, millis = map(int, re.split(r"[:,.]", timestamp))
    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"Invalid SRT timestamp: {timestamp}")
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis


def read_srt(path: Path) -> list[Cue]:
    content = path.read_text(encoding="utf-8-sig").strip()
    cues: list[Cue] = []
    for block in re.split(r"\n(?:[ \t]*\n)+", content):
        lines = block.splitlines()
        if lines and lines[0].strip().isdigit():
            lines = lines[1:]
        timing = CUE_TIME.fullmatch(lines[0].strip()) if lines else None
        if timing is None:
            raise ValueError(f"Invalid SRT timing in {path.name}, cue {len(cues) + 1}")
        start, end = map(_milliseconds, timing.groups())
        text = html.unescape(SRT_TAG.sub("", " ".join(line.strip() for line in lines[1:]))).strip()
        if not start < end or not 1 <= len(text) <= 5000:
            raise ValueError(f"Invalid SRT duration or text in {path.name}, cue {len(cues) + 1}")
        cues.append(Cue(start, end, text))
    return sorted(cues, key=lambda cue: cue.start_ms)


def read_targets(path: Path, lang: str) -> list[Target]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, list) or not data:
        raise ValueError("The words JSON must be a non-empty array of word objects")
    targets: list[Target] = []
    seen: set[str] = set()
    for number, word in enumerate(data, start=1):
        if not isinstance(word, dict) or word.get("lang", lang) != lang:
            raise ValueError(f"Word {number} must be an object with lang matching --lang")
        text, meaning = word.get("text"), word.get("meaning_zh")
        if (not isinstance(text, str) or not 1 <= len(text.strip()) <= 200
                or not isinstance(meaning, str) or not 1 <= len(meaning.strip()) <= 5000):
            raise ValueError(f"Word {number} needs text and meaning_zh")
        text = unicodedata.normalize("NFC", text.strip())
        key = text.casefold() if lang == "en" else text
        if key in seen:
            raise ValueError(f"Duplicate target word: {text}")
        seen.add(key)
        fields: dict[str, Any] = {"lang": lang, "text": text, "meaning_zh": meaning.strip()}
        for name in WORD_FIELDS:
            if name in word:
                if not isinstance(word[name], str):
                    raise ValueError(f"Word {number}: {name} must be a string")
                fields[name] = word[name]
        if "tags" in word:
            if not isinstance(word["tags"], list) or any(not isinstance(tag, str) for tag in word["tags"]):
                raise ValueError(f"Word {number}: tags must be an array of strings")
            fields["tags"] = word["tags"]
        pattern = re.escape(text)
        match = re.compile(rf"(?<!\w){pattern}(?!\w)", re.IGNORECASE) if lang == "en" else re.compile(pattern)
        targets.append(Target(match, fields))
    return targets


def _translation(cue: Cue, translations: list[Cue]) -> str:
    best_overlap = 0
    result = "（未提供中文字幕）"
    for subtitle in translations:
        if subtitle.start_ms >= cue.end_ms:
            break
        overlap = min(cue.end_ms, subtitle.end_ms) - max(cue.start_ms, subtitle.start_ms)
        if overlap > best_overlap:
            best_overlap, result = overlap, subtitle.text
    return result


def _extract_clip(ffmpeg: str, video: Path, cue: Cue, image: Path, audio: Path) -> None:
    common = [ffmpeg, "-nostdin", "-v", "error", "-protocol_whitelist", "file"]
    duration = (cue.end_ms - cue.start_ms) / 1000
    midpoint = (cue.start_ms + cue.end_ms) / 2000
    commands = [
        [*common, "-ss", f"{midpoint:.3f}", "-i", str(video), "-map", "0:v:0", "-frames:v", "1",
         "-vf", "scale='min(960,iw)':-2", "-c:v", "libwebp", "-f", "webp", str(image)],
        [*common, "-ss", f"{cue.start_ms / 1000:.3f}", "-i", str(video), "-map", "0:a:0",
         "-t", f"{duration:.3f}", "-c:a", "libmp3lame", "-q:a", "4", str(audio)],
    ]
    for command, output in zip(commands, (image, audio), strict=True):
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode or not output.is_file() or not output.stat().st_size:
            detail = result.stderr.strip() or "no media was produced"
            raise ValueError(f"ffmpeg failed at {cue.start_ms} ms ({output.suffix}): {detail}")


def build_pack(options: Options) -> tuple[int, int]:
    if not SLUG.fullmatch(options.deck_id) or len(options.deck_id) > 120 or options.deck_id == "custom-saved":
        raise ValueError("--deck-id must be a non-reserved lowercase slug (up to 120 characters)")
    if not 1 <= len(options.deck_name.strip()) <= 200 or options.output.suffix.lower() != ".zip":
        raise ValueError("Use a non-empty --deck-name (up to 200 characters) and a .zip --output")
    video = options.video.resolve(strict=True)
    if not video.is_file():
        raise ValueError("--video must point to a local video file")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise ValueError("ffmpeg is required on PATH")
    source_title = options.source_title or video.stem
    source_key = hashlib.sha256(source_title.encode("utf-8")).hexdigest()[:16]
    cues = read_srt(options.srt)
    translations = read_srt(options.zh_srt) if options.zh_srt else []
    targets = read_targets(options.words, options.lang)
    matches: list[tuple[Cue, list[Target]]] = []
    for cue in cues:
        text = unicodedata.normalize("NFC", cue.text)
        if matched := [target for target in targets if target.match.search(text)]:
            matches.append((cue, matched))
            if len(matches) > MAX_MATCHED_CUES:
                raise ValueError(f"Too many matching cues for one pack (maximum {MAX_MATCHED_CUES})")
    if not matches:
        raise ValueError("No target words matched the subtitles")

    uncompressed = 0
    with TemporaryDirectory(prefix=".clip-pack-", dir=options.output.parent) as temp:
        staging = Path(temp)
        zip_path = staging / "pack.zip"
        with ZipFile(zip_path, "w", ZIP_DEFLATED) as archive:
            for number, (cue, matched) in enumerate(matches, start=1):
                key = f"{source_key}-{cue.start_ms}-{cue.end_ms}-{number}"
                image, audio = staging / "frame.webp", staging / "clip.mp3"
                _extract_clip(ffmpeg, video, cue, image, audio)
                image_path, audio_path = f"media/{key}.webp", f"media/{key}.mp3"
                for file, member in ((image, image_path), (audio, audio_path)):
                    uncompressed += file.stat().st_size
                    if uncompressed > MAX_UNCOMPRESSED_BYTES:
                        raise ValueError("Pack exceeds the backend's 60 MiB uncompressed limit")
                    archive.write(file, member, compress_type=ZIP_STORED)
                    if zip_path.stat().st_size > MAX_ZIP_BYTES:
                        raise ValueError("Pack exceeds the backend's 50 MiB upload limit")
                    file.unlink()
                example = {
                    "external_key": key, "source_type": options.category, "sentence": cue.text,
                    "translation_zh": _translation(cue, translations), "source_title": source_title,
                    "source_meta": {"start_ms": cue.start_ms, "end_ms": cue.end_ms},
                    "media": {"audio": audio_path, "image": image_path, "duration_ms": cue.end_ms - cue.start_ms},
                }
                for target in matched:
                    target.examples.append(example)
            words = [dict(target.fields, examples=target.examples) for target in targets if target.examples]
            manifest = json.dumps({
                "schema": "kotobit-pack-v1",
                "deck": {"id": options.deck_id, "name": options.deck_name.strip(), "lang": options.lang,
                         "category": options.category},
                "words": words,
            }, ensure_ascii=False).encode("utf-8")
            if uncompressed + len(manifest) > MAX_UNCOMPRESSED_BYTES:
                raise ValueError("Pack exceeds the backend's 60 MiB uncompressed limit")
            archive.writestr("pack.json", manifest)
        if zip_path.stat().st_size > MAX_ZIP_BYTES:
            raise ValueError("Pack exceeds the backend's 50 MiB upload limit")
        zip_path.replace(options.output)
    return len(words), len(matches)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build a kotobit-pack-v1 ZIP with one WebP frame and MP3 clip per matched subtitle cue.",
    )
    parser.add_argument("--video", type=Path, required=True, help="local video with video and audio tracks")
    parser.add_argument("--srt", type=Path, required=True, help="UTF-8 subtitle file in the study language")
    parser.add_argument("--zh-srt", type=Path, help="optional UTF-8 Chinese SRT; aligned by timestamp overlap")
    parser.add_argument("--words", type=Path, required=True, help='JSON array of {"text": ..., "meaning_zh": ...}')
    parser.add_argument("--lang", choices=("en", "ja"), required=True, help="study language")
    parser.add_argument("--deck-id", required=True, help="lowercase deck slug, e.g. drama-episode-1")
    parser.add_argument("--deck-name", required=True, help="display name for the deck")
    parser.add_argument("--category", choices=("anime", "drama", "real_life"), default="real_life")
    parser.add_argument("--source-title", help="episode or scene title; defaults to the video filename stem")
    parser.add_argument("--output", type=Path, required=True, help="destination .zip file")
    options = Options()
    parser.parse_args(namespace=options)
    try:
        word_count, cue_count = build_pack(options)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Wrote {options.output} ({word_count} words, {cue_count} subtitle clips)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
