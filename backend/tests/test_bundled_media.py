"""Offline release checks for the repository's public media, independent of the pack upload API."""
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from zipfile import ZipFile

import pytest

from app.config import PROJECT_DIR
from app.episode_library import EPISODES
from app.pack_archive import _archive_index, _manifest_prefix, read_pack
from app.packs import Pack, safe_relative_path

PACKS = PROJECT_DIR / "packs"
ARCHIVES = sorted(PACKS.glob("*.zip"))
LIBRARIES = sorted((PACKS / "series").glob("*/episodes.json"))
NARRATED_DECKS = {"anime-sol-levante", "anime-taro-train", "ja-scene-clips"}
DURATION_TOLERANCE_MS = 120  # A small allowance for video frames and codec padding.


def file_sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def load_archive(archive):
    prefix = _manifest_prefix(_archive_index(archive))
    with archive.open(prefix + "pack.json") as file:
        return prefix, Pack.model_validate(read_pack(file))


def video_examples(pack):
    for word in pack.words:
        for example in word.examples:
            if example.media and example.media.video:
                yield word.text, example


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_file(path, expected_hash, expected_bytes=None):
    assert path.is_file() and path.stat().st_size > 0, path
    if expected_bytes is not None:
        assert path.stat().st_size == expected_bytes, path
    assert file_sha256(path) == expected_hash, path


def check_streams(path, expected_ms, *, video):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name",
         "-of", "json", str(path)], capture_output=True, timeout=20, check=True,
    )
    media = json.loads(probe.stdout)
    if video:
        assert {"h264", "aac"} <= {stream["codec_name"] for stream in media["streams"]}, path
    else:
        assert {stream["codec_type"] for stream in media["streams"]} == {"audio"}, path
    assert abs(float(media["format"]["duration"]) * 1000 - expected_ms) <= DURATION_TOLERANCE_MS, (
        media["format"]["duration"], expected_ms
    )


def test_published_archives_match_their_release_checksums():
    expected = {}
    for line in (PACKS / "media-archives.sha256").read_text().splitlines():
        digest, name = line.split("  ", 1)
        assert name not in expected, name
        expected[name] = digest
    assert ARCHIVES and {p.name: file_sha256(p) for p in ARCHIVES} == expected


@pytest.mark.parametrize("path", ARCHIVES, ids=lambda p: p.name)
def test_bundled_zip_references_and_clip_windows(path):
    with ZipFile(path) as archive:
        prefix, pack = load_archive(archive)
        assert archive.testzip() is None, path
        for word in pack.words:
            for example in word.examples:
                media = example.media
                if not media:
                    continue
                for ref in (media.audio, media.video, media.image):
                    if ref:
                        member = archive.getinfo(prefix + safe_relative_path(ref))
                        assert not member.is_dir() and member.file_size > 0, ref
        if pack.deck.meta.get("has_local_video") is True:
            assert any(video_examples(pack)), f"{pack.deck.id}: advertised local video is missing"
        for word, example in video_examples(pack):
            meta = example.source_meta
            start, end = meta["start_ms"], meta["end_ms"]
            assert 0 <= start < end and end - start == example.media.duration_ms, (word, example.external_key)
            if "match_start_ms" in meta or "match_end_ms" in meta:
                assert start <= meta["match_start_ms"] < meta["match_end_ms"] <= end, word
            if pack.deck.id in NARRATED_DECKS:
                assert "合成旁白" in meta.get("audio_source", ""), word
                assert meta.get("voice_license_url", "").startswith("https://"), word
            elif pack.deck.id == "anime-kosys":
                assert meta.get("audio_source") == "作品日语原声", word


@pytest.mark.skipif(not shutil.which("ffprobe"), reason="Install ffprobe to inspect playable short clips")
@pytest.mark.parametrize("path", ARCHIVES, ids=lambda p: p.name)
def test_short_clip_and_audio_streams_match_the_declared_durations(path, tmp_path):
    with ZipFile(path) as archive:
        prefix, pack = load_archive(archive)
        assets = {}
        for _, example in video_examples(pack):
            for kind, ref in (("video", example.media.video), ("audio", example.media.audio)):
                if ref:
                    duration = example.media.duration_ms
                    assert assets.setdefault((kind, ref), duration) == duration, ref
        for (kind, ref), duration in assets.items():
            # ffprobe needs a seekable input to read the length of a standalone MP3.
            local = tmp_path / ("preview" + Path(ref).suffix)
            local.write_bytes(archive.read(prefix + safe_relative_path(ref)))
            try:
                check_streams(local, duration, video=kind == "video")
            except (AssertionError, subprocess.SubprocessError, KeyError, ValueError) as error:
                pytest.fail(f"{path.name} / {ref}: {error}")


@pytest.fixture(scope="module")
def library_packs():
    packs = {}
    for path in ARCHIVES:
        with ZipFile(path) as archive:
            _, pack = load_archive(archive)
        if pack.deck.meta.get("has_episode_library") is True:
            assert pack.deck.id not in packs, pack.deck.id
            packs[pack.deck.id] = (path, pack)
    return packs


def test_declared_library_decks_have_an_episode_manifest(library_packs):
    assert set(library_packs) == {path.parent.name for path in LIBRARIES}


@pytest.mark.parametrize("manifest", LIBRARIES, ids=lambda p: p.parent.name)
def test_episode_words_and_source_footage_match_the_published_clips(manifest, library_packs):
    folder = manifest.parent
    archive_path, pack = library_packs[folder.name]
    episodes = EPISODES.validate_json(manifest.read_bytes())
    source_urls = {episode.source_url for episode in episodes}
    groups = defaultdict(set)
    clips_by_source = defaultdict(dict)
    for word, example in video_examples(pack):
        meta = example.source_meta
        if meta.get("source_url") in source_urls:
            key = (meta["source_url"], meta["start_ms"], meta["end_ms"], example.sentence, example.translation_zh)
            groups[key].add(word)
            clip = (example.media.video, meta["start_ms"], meta["end_ms"])
            clips = clips_by_source[meta["source_url"]]
            assert clips.setdefault(example.external_key, clip) == clip, example.external_key
    visible = {}
    for episode in episodes:
        if folder.name in NARRATED_DECKS:
            assert episode.cue_style == "narration", episode.id
        for cue in episode.cues:
            key = (episode.source_url, cue.start_ms, cue.end_ms, cue.sentence, cue.translation_zh)
            assert key not in visible and len(set(cue.words)) == len(cue.words), (episode.id, key)
            visible[key] = set(cue.words)
    assert groups and visible == groups, folder.name

    # The mix was created from a particular release of the ZIP. A later deck-metadata edit can
    # change the ZIP checksum without changing any narrated clip used by the finished film.
    with ZipFile(archive_path) as archive:
        prefix, _ = load_archive(archive)
        for source in read_json(folder / "sources.json"):
            if "mix_validation" not in source:
                continue
            windows = source["mix_validation"]["voice_windows"]
            clips = clips_by_source[source["source_url"]]
            assert len(windows) == len(clips) and {w["key"] for w in windows} == clips.keys()
            for window in windows:
                video, start, end = clips[window["key"]]
                assert (window["start_ms"], window["end_ms"]) == (start, end), video
                assert hashlib.sha256(archive.read(prefix + video)).hexdigest() == window["canonical_clip_sha256"], video


def check_sidecar(folder, filename, expected_filename, digest, size=None):
    assert filename == expected_filename and filename == Path(filename).name, (folder.name, filename, expected_filename)
    check_file(folder / filename, digest, size)
    return filename


@pytest.mark.parametrize("manifest", LIBRARIES, ids=lambda p: p.parent.name)
def test_episode_assets_and_caption_provenance(manifest):
    folder = manifest.parent
    series = EPISODES.validate_json(manifest.read_bytes())
    episodes = {e.id: e for e in series}
    sources = read_json(folder / "sources.json")
    assert len(episodes) == len(series) == len(sources) and {s["id"] for s in sources} == episodes.keys()
    verified = set()
    for source in sources:
        episode = episodes[source["id"]]
        for field in ("video", "poster", "captions", "duration_ms", "source_url", "credits_url", "license_url"):
            assert source[field] == getattr(episode, field), (folder.name, episode.id, field)
        assert source.get("cue_style") == episode.cue_style
        for prefix in ("source", "output"):
            assert re.fullmatch(r"[0-9a-f]{64}", source[prefix + "_sha256"]), (episode.id, prefix)
            assert source[prefix + "_bytes"] > 0
        assert abs(source["source_duration_seconds"] * 1000 - episode.duration_ms) <= DURATION_TOLERANCE_MS
        for field in ("poster", "captions", "japanese_captions", "chinese_captions"):
            if field + "_sha256" in source:
                name = getattr(episode, field)
                assert name, (episode.id, field)
                check_file(folder / name, source[field + "_sha256"], source[field + "_bytes"])
                verified.add(name)
        official = source.get("official_caption_source")
        if official:
            verified.add(check_sidecar(folder, official["output"], episode.japanese_captions,
                                       official["output_sha256"], official["output_bytes"]))
    translations = folder / "translations.json"
    if translations.exists():
        for item in read_json(translations)["episodes"]:
            episode = episodes[item["episode_id"]]
            assert item["video"] == episode.video
            verified.add(check_sidecar(folder, item["japanese_caption_file"], episode.japanese_captions,
                                       item["japanese_caption_sha256"]))
            verified.add(check_sidecar(folder, item["chinese_captions"], episode.chinese_captions,
                                       item["output_sha256"], item["output_bytes"]))
    excerpts = folder / "verified-captions.json"
    if excerpts.exists():
        for item in read_json(excerpts)["episodes"]:
            episode = episodes[item["episode_id"]]
            assert episode.caption_scope == "verified" and item["audio"] == episode.video
            for lang, field in (("ja", "japanese_captions"), ("zh", "chinese_captions")):
                track = item["caption_tracks"][lang]
                verified.add(check_sidecar(folder, track["filename"], getattr(episode, field),
                                           track["sha256"], track["bytes"]))
    required = {name for e in series for name in (e.poster, e.captions, e.japanese_captions, e.chinese_captions) if name}
    assert verified == required, folder.name


def test_installed_episode_mp4_checksums_when_available():
    external = os.environ.get("KOTOBIT_SERIES_MEDIA")
    checked = []
    for manifest in LIBRARIES:
        folder = Path(external) / manifest.parent.name if external else manifest.parent
        sources = {s["id"]: s for s in read_json(manifest.parent / "sources.json")}
        for episode in EPISODES.validate_json(manifest.read_bytes()):
            path = folder / episode.video
            if external or path.exists():
                source = sources[episode.id]
                check_file(path, source["output_sha256"], source["output_bytes"])
                if shutil.which("ffprobe"):
                    check_streams(path, episode.duration_ms, video=True)
                checked.append(path)
    if not checked:
        pytest.skip("Full movies are distributed separately; set KOTOBIT_SERIES_MEDIA to verify installed copies.")
