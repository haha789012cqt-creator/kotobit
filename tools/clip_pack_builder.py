#!/usr/bin/env python3
"""Build a Kotobit content pack from local videos and subtitles."""

import argparse
import hashlib
import html
import json
import re
import shutil
import subprocess
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

TIMECODE = r"\d{2,}:\d{2}:\d{2}[,.]\d{3}"
CUE_TIME = re.compile(rf"^({TIMECODE})\s+-->\s+({TIMECODE})(?:\s+.*)?$")
SRT_TAG = re.compile(r"</?(?:b|i|u|font)(?:\s+[^<>]*)?>", re.IGNORECASE)
ASS_TIME = re.compile(r"(\d+):([0-5]\d):([0-5]\d)\.(\d{1,3})")
ASS_OVERRIDE = re.compile(r"(\{[^{}]*\})")
ASS_DRAWING_MODE = re.compile(r"\\p\s*(\d+)|\\r[^\\}]*", re.IGNORECASE)
ASS_SPACING = re.compile(r"\\[Nnh]")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MAX_ZIP_BYTES = 50 * 1024**2
MAX_UNCOMPRESSED_BYTES = 60 * 1024**2
MAX_ARCHIVE_ENTRIES = 2000
MAX_EXAMPLE_TEXT = 5000
NO_TRANSLATION = "（未提供中文字幕）"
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
    original_examples: list[dict[str, Any]]
    examples: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class Episode:
    video: Path
    srt: Path
    zh_srt: Path | None
    title: str
    credits: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Clip:
    key: str
    video: Path
    window: Cue
    matched_cue: Cue

    @property
    def image_path(self) -> str:
        return f"media/{self.key}.webp"

    @property
    def audio_path(self) -> str:
        return f"media/{self.key}.mp3"

    @property
    def video_path(self) -> str:
        return f"media/{self.key}.mp4"


class Options(argparse.Namespace):
    video: list[Path]
    srt: list[Path]
    zh_srt: list[Path]
    source_title: list[str]
    episodes_manifest: Path | None
    words: Path
    lang: str
    deck_id: str
    deck_name: str
    category: str
    output: Path
    context_before: int
    context_after: int
    context_gap_ms: int
    max_clip_ms: int
    max_examples_per_word: int
    include_video: bool
    keep_unmatched: bool
    no_size_limit: bool

    @property
    def use_context(self) -> bool:
        return bool(self.context_before or self.context_after)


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
        if not start < end or not 1 <= len(text) <= MAX_EXAMPLE_TEXT:
            raise ValueError(f"Invalid SRT duration or text in {path.name}, cue {len(cues) + 1}")
        cues.append(Cue(start, end, text))
    return sorted(cues, key=lambda cue: cue.start_ms)


def _ass_milliseconds(timestamp: str) -> int:
    timing = ASS_TIME.fullmatch(timestamp.strip())
    if timing is None:
        raise ValueError(f"Invalid ASS/SSA timestamp: {timestamp.strip()}")
    hours, minutes, seconds, fraction = timing.groups()
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(fraction.ljust(3, "0"))


def _ass_text(text: str) -> str:
    drawing = False
    parts: list[str] = []
    for index, part in enumerate(ASS_OVERRIDE.split(text)):
        if index % 2:
            for mode in ASS_DRAWING_MODE.finditer(part):
                drawing = bool(int(mode[1])) if mode[1] else False
        elif not drawing:
            parts.append(ASS_SPACING.sub(" ", part))
    return " ".join("".join(parts).split())


def _ass_fields(values: str, columns: list[str]) -> dict[str, str]:
    """Split around Text from both ends so dialogue can contain commas."""
    text_index = columns.index("text")
    leading = values.split(",", text_index)
    trailing = leading.pop().rsplit(",", len(columns) - text_index - 1)
    return dict(zip(columns, leading + trailing, strict=True))


def read_ass(path: Path) -> list[Cue]:
    cues: list[Cue] = []
    in_events = False
    columns = ["marked" if path.suffix.lower() == ".ssa" else "layer", "start", "end", "style",
               "name", "marginl", "marginr", "marginv", "effect", "text"]
    with path.open(encoding="utf-8-sig") as subtitle:
        for number, line in enumerate(subtitle, 1):
            line = line.strip()
            if line.startswith("[") and line.endswith("]"):
                in_events = line.casefold() == "[events]"
            if not in_events:
                continue
            kind, _, values = line.partition(":")
            try:
                match kind.strip().casefold():
                    case "format":
                        columns = [name.strip().casefold() for name in values.split(",")]
                        if len(set(columns)) != len(columns) or not {"start", "end", "text"} <= set(columns):
                            raise ValueError("Format must contain unique columns including Start, End, and Text")
                    case "dialogue":
                        fields = _ass_fields(values, columns)
                        text = _ass_text(fields["text"])
                        if not text:
                            continue
                        start, end = _ass_milliseconds(fields["start"]), _ass_milliseconds(fields["end"])
                        if not start < end or len(text) > MAX_EXAMPLE_TEXT:
                            raise ValueError("Invalid dialogue duration or text length")
                        cues.append(Cue(start, end, text))
            except ValueError as exc:
                raise ValueError(f"Invalid ASS/SSA in {path.name}, line {number}: {exc}") from exc
    return sorted(cues, key=lambda cue: cue.start_ms)


def read_subtitles(path: Path) -> list[Cue]:
    return read_ass(path) if path.suffix.lower() in {".ass", ".ssa"} else read_srt(path)


def _text_examples(word: dict[str, Any], number: int) -> list[dict[str, Any]]:
    examples = word.get("examples", [])
    if not isinstance(examples, list) or any(not isinstance(example, dict) for example in examples):
        raise ValueError(f"Word {number}: examples must be an array of objects")
    return [({key: value for key, value in example.items() if key != "media"}
             if example.get("media") is not None else example) for example in examples]


def read_targets(path: Path, lang: str, keep_unmatched: bool = False) -> list[Target]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        if data.get("schema") != "kotobit-pack-v1" or not isinstance(data.get("deck"), dict):
            raise ValueError("The words JSON object must be a kotobit-pack-v1 pack")
        data = data.get("words")
    if not isinstance(data, list) or not data:
        raise ValueError("The words JSON must provide a non-empty array of word objects")
    targets: list[Target] = []
    seen: set[str] = set()
    for number, word in enumerate(data, start=1):
        if not isinstance(word, dict) or word.get("lang", lang) != lang:
            raise ValueError(f"Word {number} must be an object with lang matching --lang")
        text, meaning = word.get("text"), word.get("meaning_zh")
        if (not isinstance(text, str) or not 1 <= len(text.strip()) <= 200
                or not isinstance(meaning, str) or not 1 <= len(meaning.strip()) <= MAX_EXAMPLE_TEXT):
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
        targets.append(Target(match, fields, _text_examples(word, number) if keep_unmatched else []))
    return targets


def _manifest_episodes(path: Path) -> Iterable[Episode]:
    entries = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(entries, dict):
        entries = entries.get("episodes")
    if not isinstance(entries, list) or not entries:
        raise ValueError("--episodes-manifest must provide a non-empty episodes array")
    for number, entry in enumerate(entries, 1):
        if not isinstance(entry, dict) or any(
            not isinstance(entry.get(name), str) or not entry[name].strip() for name in ("video", "srt")
        ):
            raise ValueError(f"Manifest episode {number} needs video and srt paths")
        chinese, title = entry.get("zh_srt"), entry.get("source_title")
        if (chinese is not None and (not isinstance(chinese, str) or not chinese.strip())
                or title is not None and not isinstance(title, str)):
            raise ValueError(f"Manifest episode {number}: zh_srt and source_title must be strings or null")
        credits = {key: entry[key] for key in ("attribution", "source_url", "license_url") if key in entry}
        if any(not isinstance(value, str) or not value.strip() for value in credits.values()):
            raise ValueError(f"Manifest episode {number}: credits must be non-empty strings")
        video = path.parent / entry["video"]
        yield Episode(video, path.parent / entry["srt"], path.parent / chinese if chinese else None,
                      title or video.stem, credits)


def read_episodes(options: Options) -> list[Episode]:
    count = len(options.video)
    if count != len(options.srt):
        raise ValueError("Provide one --srt for each --video, in the same order")
    if len(options.zh_srt) > count or len(options.source_title) > count:
        raise ValueError("--zh-srt and --source-title must refer to episodes specified with --video")
    titles = options.source_title
    if len(titles) == 1 and titles[0] and count > 1:
        stems = [video.stem for video in options.video]
        suffixes = stems if len(set(stems)) == count else [str(index) for index in range(1, count + 1)]
        titles = [f"{titles[0]} — {suffix}" for suffix in suffixes]
    episodes = [Episode(video, srt, chinese if chinese != Path("-") else None, title or video.stem)
                for video, srt, chinese, title in zip(
                    options.video, options.srt, options.zh_srt + [None] * (count - len(options.zh_srt)),
                    titles + [None] * (count - len(titles)), strict=True,
                )]
    if options.episodes_manifest:
        episodes.extend(_manifest_episodes(options.episodes_manifest))
    if not episodes:
        raise ValueError("Provide --video and --srt or an --episodes-manifest")
    return episodes


def _load_tagger() -> Callable[[str], Iterable[Any]] | None:
    try:
        from fugashi import Tagger

        return Tagger()
    except (ImportError, OSError, RuntimeError, ValueError):
        return None


def _lemmas(tokens: Iterable[Any]) -> set[str]:
    return {unicodedata.normalize("NFC", form) for token in tokens for attr in ("lemma", "orthBase")
            if isinstance(form := getattr(token.feature, attr, None), str) and form and form != "*"}


def _context_window(cues: list[Cue], index: int, options: Options) -> tuple[Cue, int] | None:
    anchor = cues[index]
    if not options.use_context:
        return anchor, 1
    left = right = index
    start, end = anchor.start_ms, anchor.end_ms
    if end - start > options.max_clip_ms:
        return None
    joiner = "" if options.lang == "ja" else " "
    length = len(anchor.text)
    for direction, count in ((-1, options.context_before), (1, options.context_after)):
        for _ in range(count):
            adjacent = left - 1 if direction == -1 else right + 1
            if not 0 <= adjacent < len(cues):
                break
            candidate = cues[adjacent]
            gap = start - candidate.end_ms if direction == -1 else candidate.start_ms - end
            next_end = max(end, candidate.end_ms)
            next_start = min(start, candidate.start_ms)
            next_length = length + len(candidate.text) + len(joiner)
            if (gap > options.context_gap_ms or next_end - next_start > options.max_clip_ms
                    or next_length > MAX_EXAMPLE_TEXT):
                break
            start, end, length = next_start, next_end, next_length
            if direction == -1:
                left = adjacent
            else:
                right = adjacent
    return Cue(start, end, joiner.join(cue.text for cue in cues[left:right + 1])), right - left + 1


def _translation(window: Cue, translations: list[Cue], use_context: bool) -> str:
    overlaps: list[tuple[int, str]] = []
    for cue in translations:
        if cue.start_ms >= window.end_ms:
            break
        overlap = min(window.end_ms, cue.end_ms) - max(window.start_ms, cue.start_ms)
        if overlap > 0:
            overlaps.append((overlap, cue.text))
    if not overlaps:
        return NO_TRANSLATION
    if not use_context:
        return max(overlaps, key=lambda match: match[0])[1]
    text = "".join(text for _, text in overlaps)
    if len(text) > MAX_EXAMPLE_TEXT:
        raise ValueError(f"Chinese translation exceeds {MAX_EXAMPLE_TEXT} characters at {window.start_ms} ms")
    return text


def _extract_clip(ffmpeg: str, clip: Clip, image: Path, audio: Path, video: Path | None) -> None:
    common = [ffmpeg, "-nostdin", "-v", "error", "-protocol_whitelist", "file"]
    duration = (clip.window.end_ms - clip.window.start_ms) / 1000
    midpoint = (clip.matched_cue.start_ms + clip.matched_cue.end_ms) / 2000
    commands = [
        [*common, "-ss", f"{midpoint:.3f}", "-i", str(clip.video), "-map", "0:v:0", "-frames:v", "1",
         "-vf", "scale='min(960,iw)':-2", "-c:v", "libwebp", "-f", "webp", str(image)],
        [*common, "-ss", f"{clip.window.start_ms / 1000:.3f}", "-i", str(clip.video), "-map", "0:a:0",
         "-t", f"{duration:.3f}", "-c:a", "libmp3lame", "-q:a", "4", str(audio)],
    ]
    outputs = [image, audio]
    if video is not None:
        commands.append([
            *common, "-ss", f"{clip.window.start_ms / 1000:.3f}", "-i", str(clip.video),
            "-t", f"{duration:.3f}", "-map", "0:v:0", "-map", "0:a:0",
            "-vf", "scale=w='min(854,iw)':h='min(480,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "24", "-preset", "fast",
            "-c:a", "aac", "-ac", "2", "-b:a", "96k", "-movflags", "+faststart", str(video),
        ])
        outputs.append(video)
    for command, output in zip(commands, outputs, strict=True):
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode or not output.is_file() or not output.stat().st_size:
            detail = result.stderr.strip() or "no media was produced"
            raise ValueError(f"ffmpeg failed for {clip.video.name} at {clip.window.start_ms} ms "
                             f"({output.suffix}): {detail}")


def _plan_clips(options: Options, episodes: list[Episode], targets: list[Target]) -> list[Clip]:
    tagger = _load_tagger() if options.lang == "ja" else None
    active = targets.copy()
    clips: list[Clip] = []
    max_clips = (MAX_ARCHIVE_ENTRIES - 1) // (3 if options.include_video else 2)
    for episode in episodes:
        video = episode.video.resolve(strict=True)
        if not video.is_file():
            raise ValueError(f"Not a local video file: {episode.video}")
        source_key = hashlib.sha256(episode.title.encode("utf-8")).hexdigest()[:16]
        cues = read_subtitles(episode.srt)
        translations = read_subtitles(episode.zh_srt) if episode.zh_srt else []
        for index, cue in enumerate(cues):
            if not active:
                break
            text = unicodedata.normalize("NFC", cue.text)
            lemmas = _lemmas(tagger(text)) if tagger is not None else set()
            matched = [target for target in active if target.fields["text"] in lemmas or target.match.search(text)]
            if not matched or (context := _context_window(cues, index, options)) is None:
                continue
            if len(clips) == max_clips:
                raise ValueError(f"Too many matching cues for one pack (maximum {max_clips})")
            window, cue_count = context
            clip = Clip(f"{source_key}-{cue.start_ms}-{cue.end_ms}-{len(clips) + 1}", video, window, cue)
            clips.append(clip)
            example = {
                "external_key": clip.key, "source_type": options.category, "sentence": window.text,
                "translation_zh": _translation(window, translations, options.use_context),
                "source_title": episode.title,
                "source_meta": {"start_ms": window.start_ms, "end_ms": window.end_ms,
                                "match_start_ms": cue.start_ms, "match_end_ms": cue.end_ms,
                                "context_cues": cue_count, **episode.credits},
                "media": {"audio": clip.audio_path, "image": clip.image_path,
                          "duration_ms": window.end_ms - window.start_ms},
            }
            if options.include_video:
                example["media"]["video"] = clip.video_path
            for target in matched:
                target.examples.append(example)
            active = [target for target in active if len(target.examples) < options.max_examples_per_word]
    return clips


def _check_upload_size(zip_path: Path, no_size_limit: bool) -> None:
    if not no_size_limit and zip_path.stat().st_size > MAX_ZIP_BYTES:
        raise ValueError("Pack exceeds the backend's 50 MiB upload limit (use --no-size-limit for direct CLI import)")


def _write_pack(options: Options, manifest: bytes, clips: list[Clip]) -> None:
    ffmpeg = shutil.which("ffmpeg") if clips else None
    if clips and ffmpeg is None:
        raise ValueError("ffmpeg is required on PATH")
    uncompressed = len(manifest)
    if uncompressed > MAX_UNCOMPRESSED_BYTES:
        raise ValueError("Pack exceeds the backend's 60 MiB uncompressed limit")
    with TemporaryDirectory(prefix=".clip-pack-", dir=options.output.parent) as temp:
        staging = Path(temp)
        zip_path = staging / "pack.zip"
        with ZipFile(zip_path, "w", ZIP_DEFLATED) as archive:
            for clip in clips:
                image, audio = staging / "frame.webp", staging / "clip.mp3"
                assert ffmpeg is not None
                video = staging / "clip.mp4" if options.include_video else None
                _extract_clip(ffmpeg, clip, image, audio, video)
                files = [(image, clip.image_path), (audio, clip.audio_path)]
                if video is not None:
                    files.append((video, clip.video_path))
                for file, member in files:
                    uncompressed += file.stat().st_size
                    if uncompressed > MAX_UNCOMPRESSED_BYTES:
                        raise ValueError("Pack exceeds the backend's 60 MiB uncompressed limit")
                    archive.write(file, member, compress_type=ZIP_STORED)
                    _check_upload_size(zip_path, options.no_size_limit)
                    file.unlink()
            archive.writestr("pack.json", manifest)
        _check_upload_size(zip_path, options.no_size_limit)
        zip_path.replace(options.output)


def build_pack(options: Options) -> tuple[int, int]:
    if (not SLUG.fullmatch(options.deck_id) or len(options.deck_id) > 120 or options.deck_id == "custom-saved"
            or re.fullmatch(r"saved-u[0-9]+", options.deck_id)):
        raise ValueError("--deck-id must be a non-reserved lowercase slug (up to 120 characters)")
    if not 1 <= len(options.deck_name.strip()) <= 200 or options.output.suffix.lower() != ".zip":
        raise ValueError("Use a non-empty --deck-name (up to 200 characters) and a .zip --output")
    episodes = read_episodes(options)
    targets = read_targets(options.words, options.lang, options.keep_unmatched)
    clips = _plan_clips(options, episodes, targets)
    if not clips and not options.keep_unmatched:
        raise ValueError("No target words matched the subtitles within the clip limits")
    words = [dict(target.fields, examples=target.examples or target.original_examples)
             for target in targets if target.examples or options.keep_unmatched]
    manifest = json.dumps({
        "schema": "kotobit-pack-v1",
        "deck": {"id": options.deck_id, "name": options.deck_name.strip(), "lang": options.lang,
                 "category": options.category},
        "words": words,
    }, ensure_ascii=False, allow_nan=False).encode("utf-8")
    _write_pack(options, manifest, clips)
    return len(words), len(clips)


def _nonnegative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be non-negative")
    return number


def _positive_int(value: str) -> int:
    number = _nonnegative_int(value)
    if number == 0:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a kotobit-pack-v1 ZIP with one WebP frame and MP3 clip per matched subtitle cue.",
    )
    parser.add_argument("--video", type=Path, action="append", default=[], help="local video; repeat per episode")
    parser.add_argument("--srt", type=Path, action="append", default=[],
                        help="UTF-8 SRT/ASS/SSA in the study language; repeat in video order")
    parser.add_argument("--zh-srt", type=Path, action="append", default=[],
                        help="optional Chinese SRT/ASS/SSA in video order; use '-' to skip a position")
    parser.add_argument("--words", type=Path, required=True, help="JSON word array or kotobit-pack-v1 JSON")
    parser.add_argument("--lang", choices=("en", "ja"), required=True, help="study language")
    parser.add_argument("--deck-id", required=True, help="lowercase deck slug, e.g. drama-episode-1")
    parser.add_argument("--deck-name", required=True, help="display name for the deck")
    parser.add_argument("--category", choices=("anime", "drama", "real_life"), default="real_life")
    parser.add_argument("--source-title", action="append", default=[],
                        help="episode titles in video order, or one shared title; defaults to video stems")
    parser.add_argument("--episodes-manifest", type=Path, help="JSON episode list; paths relative to the manifest")
    parser.add_argument("--context-before", type=_nonnegative_int, default=0, help="maximum cues before the match")
    parser.add_argument("--context-after", type=_nonnegative_int, default=0, help="maximum cues after the match")
    parser.add_argument("--context-gap-ms", type=_nonnegative_int, default=4500,
                        help="maximum gap between context cues (default: 4500)")
    parser.add_argument("--max-clip-ms", type=_positive_int, default=18000,
                        help="maximum clip span with context enabled (default: 18000)")
    parser.add_argument("--max-examples-per-word", type=_positive_int, default=2,
                        help="maximum clips per word across episodes (default: 2)")
    parser.add_argument("--keep-unmatched", action="store_true", help="keep unmatched words and their text examples")
    parser.add_argument("--include-video", action="store_true", help="also package a mobile H.264/AAC MP4 per scene")
    parser.add_argument("--no-size-limit", action="store_true",
                        help="skip the 50 MiB web cap only; ZIP import limits still apply")
    parser.add_argument("--output", type=Path, required=True, help="destination .zip file")
    options = Options()
    parser.parse_args(argv, namespace=options)
    try:
        word_count, cue_count = build_pack(options)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Wrote {options.output} ({word_count} words, {cue_count} subtitle clips)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
