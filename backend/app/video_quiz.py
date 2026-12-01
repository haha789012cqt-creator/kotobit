"""Match study words to local footage in the chosen pack or that work's timed trailers."""
import math
import re
from urllib.parse import urlsplit

from .catalog import JsonObject


def _official_source(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and bool(url.hostname) and url.username is None and url.password is None
                and (url.port is None or 0 < url.port <= 65535))
    except ValueError:
        return False


def verified_video_cues(meta: JsonObject) -> dict[str, JsonObject]:
    result = {}
    videos = meta.get("official_videos")
    if not isinstance(videos, list):
        return result
    seen = set()
    for video in videos:
        if not isinstance(video, dict):
            continue
        video_id, title, source, cues = (video.get(k) for k in ("youtube_id", "title", "source_url", "cues"))
        if not (isinstance(video_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id)
                and isinstance(title, str) and title.strip() and _official_source(source) and isinstance(cues, list)):
            continue
        if video_id in seen:
            continue
        seen.add(video_id)
        for cue in cues:
            if not isinstance(cue, dict):
                continue
            word, start, end, kind = (cue.get(k) for k in ("word", "start", "end", "kind"))
            if not (isinstance(word, str) and word.strip() and len(word) <= 200
                    and type(start) in (float, int) and type(end) in (float, int)
                    and 0 <= start < end <= 2**53 - 1 and kind in (None, "spoken", "onscreen")):
                continue
            result.setdefault(word, dict(youtube_id=video_id, title=title.strip(), source_url=source,
                                         start=math.floor(start), end=math.ceil(end), kind=kind))
    return result


def select_video_example(card: JsonObject, deck_id: str, cues: dict[str, JsonObject]) -> bool:
    examples = [e for e in card["examples"] if e["sentence"].strip() and e["translation_zh"].strip()]
    if not examples:
        return False
    prefix = f"/media/clips/{deck_id}/"
    for example in examples:
        url = example["video_url"] or ""
        if example["source_type"] == "anime" and url.startswith(prefix) and "/../" not in url and url.lower().endswith(".mp4"):
            card["examples"] = [example]
            return True
    if card["text"] not in cues:
        return False
    card["video_cue"] = cues[card["text"]]
    # A shared word can also have recordings from other packs. Show its example as text only.
    example = next((e for e in examples if e["source_type"] == "anime" and not e["video_url"]), examples[0])
    card["examples"] = [dict(example, audio_url=None, video_url=None, image_url=None)]
    return True
