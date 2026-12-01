import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from zipfile import ZipFile

import pytest

from app import bulk_import
from app.db import connect
from app.packs import Pack

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from tools import clip_pack_builder as builder
finally:
    sys.path.pop(0)


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def word(text, meaning="释义", **fields):
    return {"text": text, "meaning_zh": meaning, **fields}


def srt(path, *cues):
    def timestamp(ms):
        seconds, ms = divmod(ms, 1000)
        minutes, seconds = divmod(seconds, 60)
        return f"{minutes // 60:02}:{minutes % 60:02}:{seconds:02},{ms:03}"

    path.write_text("\n\n".join(
        f"{index}\n{timestamp(start)} --> {timestamp(end)}\n{text}"
        for index, (start, end, text) in enumerate(cues, 1)
    ), encoding="utf-8")
    return path


@pytest.fixture
def cli(tmp_path, monkeypatch):
    commands = []

    def ffmpeg(command, *, capture_output, text):
        assert command[0] == "ffmpeg" and capture_output and text
        commands.append(command)
        Path(command[-1]).write_bytes(b"mock media")
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(builder.shutil, "which", lambda name: name if name == "ffmpeg" else None)
    monkeypatch.setattr(builder, "subprocess", SimpleNamespace(run=ffmpeg))
    output = tmp_path / "clip.zip"

    def run(*args, words=None, lang="en"):
        if words is None:
            words = [word("match")]
        words_path = write_json(tmp_path / "words.json", words)
        invocation = ["--words", words_path, "--lang", lang, "--deck-id", "clip-test",
                      "--deck-name", "Clip test", "--output", output, *args]
        assert builder.main(list(map(str, invocation))) == 0
        with ZipFile(output) as archive:
            manifest = json.loads(archive.read("pack.json"))
            Pack.model_validate(manifest)
            return manifest, archive.namelist()

    return run, commands, output


def local_episode(directory, name, *cues):
    video = directory / f"{name}.mkv"
    video.touch()
    return "--video", video, "--srt", srt(directory / f"{name}.srt", *cues)


@pytest.mark.parametrize("suffix", ["ass", "ssa"])
def test_ass_events_follow_format_and_clean_dialogue(tmp_path, cli, suffix):
    run, _, _ = cli
    _, video, _, _ = local_episode(tmp_path, "dialogue", (0, 500, "unused"))
    subtitles = tmp_path / f"dialogue.{suffix}"
    subtitles.write_text("\n".join([
        "[Script Info]", "Dialogue: not an event", "[Events]", "Format: End, Text, Start, Style",
        "Dialogue: 0:00:03.10, match again,0:00:02.00,Default",
        r"Dialogue: 0:00:04.00,{\p1}m 0 0 l 1 1,0:00:01.00,Sign",
        r"Dialogue: 0:00:02.90,{\i1}match,{\i0}\Nplease\nnow\h!{\p1}m 0 0{\p0},0:00:01.50,Default",
        r"Dialogue: 0:00:01.40,{\b1}\N,0:00:01.10,Default",
        "Comment: 0:00:01.20,match comment,0:00:01.10,Default",
        "[Fonts]", "Dialogue: not an event",
    ]), encoding="utf-8-sig")
    manifest, members = run("--video", video, "--srt", subtitles, "--context-after", 1)
    examples = manifest["words"][0]["examples"]
    assert len(members) == 5
    assert [example["sentence"] for example in examples] == ["match, please now ! match again", "match again"]
    assert [example["source_meta"]["match_start_ms"] for example in examples] == [1500, 2000]
    assert examples[0]["source_meta"]["match_end_ms"] == 2900


def test_context_merges_bounded_cues_and_seeks_matched_frame(tmp_path, cli):
    run, commands, _ = cli
    episode = local_episode(tmp_path, "dialogue", (4800, 5700, "Then we left."), (40, 300, "Too far."),
                            (7000, 7700, "Too long."), (3500, 4100, "A match!"), (2300, 3000, "Look here."))
    chinese = tmp_path / "dialogue.zh.ass"
    chinese.write_text("[Events]\nFormat: Start, End, Text\n"
                       "Dialogue: 0:00:04.20,0:00:06.00,后来走了。\n"
                       "Dialogue: 0:00:03.00,0:00:04.00,找到了！\n"
                       "Dialogue: 0:00:02.20,0:00:02.50,看这里。\n"
                       "Dialogue: 0:00:05.70,0:00:06.20,在窗口外。\n", encoding="utf-8")
    manifest, _ = run(*episode, "--zh-srt", chinese, "--context-before", 4, "--context-after", 4,
                      "--context-gap-ms", 1300, "--max-clip-ms", 3400)
    example = manifest["words"][0]["examples"][0]
    assert example["sentence"] == "Look here. A match! Then we left."
    assert example["translation_zh"] == "看这里。找到了！后来走了。"
    assert example["source_meta"] == dict(start_ms=2300, end_ms=5700, match_start_ms=3500,
                                          match_end_ms=4100, context_cues=3)
    assert example["media"]["duration_ms"] == 3400
    frame, audio = commands
    assert frame[frame.index("-ss") + 1] == "3.800"
    assert audio[audio.index("-ss") + 1] == "2.300"
    assert audio[audio.index("-t") + 1] == "3.400"


def test_context_uses_overlapping_window_edge_and_joins_japanese(tmp_path, cli, monkeypatch):
    run, _, _ = cli
    monkeypatch.setitem(sys.modules, "fugashi", None)
    episode = local_episode(tmp_path, "dialogue", (1000, 5000, "描く。"), (2100, 2300, "はい。"),
                            (5100, 5400, "行こう。"), (6000, 6500, "まだ。"))
    manifest, _ = run(*episode, "--context-after", 3, "--context-gap-ms", 100,
                      words=[word("描く")], lang="ja")
    example = manifest["words"][0]["examples"][0]
    assert example["sentence"] == "描く。はい。行こう。"
    assert example["source_meta"]["end_ms"] == 5400


def test_context_skips_match_that_already_exceeds_max_clip(tmp_path, cli):
    run, commands, _ = cli
    episode = local_episode(tmp_path, "dialogue", (0, 5000, "Long match."), (6000, 7000, "Short match."))
    manifest, _ = run(*episode, "--context-after", 1, "--max-clip-ms", 1000)
    assert [example["sentence"] for example in manifest["words"][0]["examples"]] == ["Short match."]
    assert len(commands) == 2


def test_legacy_invocation_keeps_single_cue_and_best_translation(tmp_path, cli):
    run, _, _ = cli
    episode = local_episode(tmp_path, "dialogue", (1000, 2000, "A match!"), (2050, 2500, "Next."))
    chinese = srt(tmp_path / "zh.srt", (1700, 2600, "后半句"), (0, 1700, "前半句"))
    manifest, _ = run(*episode, "--zh-srt", chinese)
    example = manifest["words"][0]["examples"][0]
    assert example["sentence"] == "A match!"
    assert example["translation_zh"] == "前半句"
    assert example["source_meta"]["start_ms"] == 1000
    assert example["source_meta"]["end_ms"] == 2000


@pytest.mark.parametrize("keep_unmatched", [False, True])
def test_text_pack_as_words_preserves_metadata_and_optionally_examples(tmp_path, cli, keep_unmatched):
    run, _, _ = cli
    episode = local_episode(tmp_path, "dialogue", (1000, 2000, "A match!"))
    text_example = {"source_type": "text", "sentence": "An original example", "translation_zh": "原有例句",
                    "reading_sentence": "reading", "source_title": "Original", "source_meta": {"page": 1},
                    "external_key": "original-example"}
    fields = {"reading": "reading", "pitch_or_pos": "noun", "meaning_en": "meaning",
              "register_tag": "casual", "notes": "note", "tags": ["tag"]}
    words = [word("match", lang="en", **fields, examples=[text_example]),
             word("absent", lang="en", **fields, examples=[text_example])]
    deck = {"schema": "kotobit-pack-v1", "deck": {"id": "old-pack", "name": "Old"}, "words": words}
    manifest, _ = run(*episode, *(["--keep-unmatched"] if keep_unmatched else []), words=deck)
    assert manifest["deck"]["id"] == "clip-test"
    matched = manifest["words"][0]
    assert {key: matched[key] for key in fields} == fields
    assert [example["sentence"] for example in matched["examples"]] == ["A match!"]
    assert manifest["words"][1:] == (words[1:] if keep_unmatched else [])


def test_keep_unmatched_can_build_a_text_only_zip_without_ffmpeg(tmp_path, cli, monkeypatch):
    run, commands, _ = cli
    monkeypatch.setattr(builder.shutil, "which", lambda name: None)
    episode = local_episode(tmp_path, "dialogue", (1000, 2000, "Nothing here."))
    example = {"sentence": "A match!", "translation_zh": "找到了！", "media": {"audio": "unbundled.mp3"}}
    manifest, members = run(*episode, "--keep-unmatched", words=[word("match", examples=[example])])
    assert manifest["words"][0]["examples"] == [{"sentence": "A match!", "translation_zh": "找到了！"}]
    assert members == ["pack.json"] and commands == []


@pytest.mark.parametrize("shared_title", [False, True])
def test_repeatable_episodes_pair_inputs_and_keep_unique_clip_keys(tmp_path, cli, shared_title):
    run, commands, _ = cli
    first = local_episode(tmp_path, "episode-1", (1000, 2000, "Match one."))
    second = local_episode(tmp_path, "episode-2", (1000, 2000, "Match two."))
    title_flags = ["--source-title", "Series"] if shared_title else ["--source-title", "One", "--source-title", "Two"]
    chinese_first = srt(tmp_path / "one.zh.srt", (1000, 2000, "第一集"))
    chinese_second = srt(tmp_path / "two.zh.srt", (1000, 2000, "第二集"))
    manifest, members = run(*first, *second, "--zh-srt", chinese_first, "--zh-srt", chinese_second, *title_flags)
    first_example, second_example = manifest["words"][0]["examples"]
    titles = [first_example["source_title"], second_example["source_title"]]
    if shared_title:
        assert all(title.startswith("Series") for title in titles)
        assert "episode-1" in titles[0] and "episode-2" in titles[1]
    else:
        assert titles == ["One", "Two"]
    assert [first_example["translation_zh"], second_example["translation_zh"]] == ["第一集", "第二集"]
    assert [command[command.index("-i") + 1] for command in commands[::2]] == [str(first[1]), str(second[1])]
    assert len(set(members)) == 5


def test_manifest_relative_paths_can_follow_cli_episodes_and_share_caps(tmp_path, cli):
    run, commands, _ = cli
    first = local_episode(tmp_path, "first", (2000, 2500, "match again"), (1000, 1500, "match first"))
    manifest_dir = tmp_path / "manifest"
    manifest_dir.mkdir()
    _, video, _, subtitles = local_episode(manifest_dir, "second", (1000, 2000, "match again with bonus"))
    manifest_path = write_json(manifest_dir / "episodes.json", {"episodes": [
        {"video": video.name, "srt": subtitles.name, "source_title": "Special"},
    ]})
    manifest, members = run(*first, "--episodes-manifest", manifest_path, "--max-examples-per-word", 1,
                            words=[word("match"), word("first"), word("bonus")])
    match, shared, bonus = [entry["examples"][0] for entry in manifest["words"]]
    assert all(len(entry["examples"]) == 1 for entry in manifest["words"])
    assert match == shared and match["sentence"] == "match first"
    assert bonus["source_title"] == "Special"
    assert bonus["translation_zh"] == "（未提供中文字幕）"
    assert len(commands) == 4 and len(members) == 5


def test_manifest_only_and_pairing_errors(tmp_path, cli):
    run, _, _ = cli
    _, video, _, subtitles = local_episode(tmp_path, "first", (1000, 2000, "A match!"))
    manifest_path = write_json(tmp_path / "episodes.json", [{"video": video.name, "srt": subtitles.name}])
    manifest, _ = run("--episodes-manifest", manifest_path)
    assert manifest["words"][0]["examples"][0]["source_title"] == "first"
    with pytest.raises(SystemExit, match="1"):
        run("--video", video, "--video", video, "--srt", subtitles)


def test_default_cap_and_missing_chinese_episode_slot(tmp_path, cli):
    run, commands, _ = cli
    first = local_episode(tmp_path, "first", (1000, 2000, "Match one."))
    second = local_episode(tmp_path, "second", (1000, 2000, "Match two."), (3000, 4000, "Match three."))
    chinese = srt(tmp_path / "second.zh.srt", (1000, 2000, "第二集"))
    manifest, _ = run(*first, *second, "--zh-srt", "-", "--zh-srt", chinese)
    examples = manifest["words"][0]["examples"]
    assert [example["sentence"] for example in examples] == ["Match one.", "Match two."]
    assert [example["translation_zh"] for example in examples] == ["（未提供中文字幕）", "第二集"]
    assert len(commands) == 4


@pytest.mark.parametrize("available", [True, False])
def test_japanese_lemma_and_literal_fallback(tmp_path, cli, monkeypatch, available):
    run, _, _ = cli
    analyzed = []
    fugashi = ModuleType("fugashi")

    def tokenize(text):
        analyzed.append(text)
        surface = text.strip("。")
        return [SimpleNamespace(surface=surface, feature=SimpleNamespace(
            lemma="描く" if surface in {"描いて", "描いた", "描こう"} else None, orthBase=None,
        ))]

    fugashi.Tagger = lambda: tokenize
    monkeypatch.setitem(sys.modules, "fugashi", fugashi if available else None)
    episode = local_episode(tmp_path, "dialogue", (1000, 2000, "描いて。"), (3000, 4000, "描いた。"),
                            (5000, 6000, "描こう。"), (7000, 8000, "描く。"), (9000, 10000, "別の語。"))
    manifest, _ = run(*episode, "--max-examples-per-word", 5, lang="ja", words=[word("描く"), word("別の語")])
    sentences = [example["sentence"] for example in manifest["words"][0]["examples"]]
    assert sentences == (["描いて。", "描いた。", "描こう。", "描く。"] if available else ["描く。"])
    assert analyzed == (["描いて。", "描いた。", "描こう。", "描く。", "別の語。"] if available else [])


def test_installed_unidic_recognizes_conjugations(tmp_path, cli):
    pytest.importorskip("fugashi")
    pytest.importorskip("unidic_lite")
    run, _, _ = cli
    episode = local_episode(tmp_path, "dialogue", (1000, 2000, "猫を描いて。"), (3000, 4000, "猫を描いた。"),
                            (5000, 6000, "猫を描こう。"))
    manifest, _ = run(*episode, "--max-examples-per-word", 3, lang="ja", words=[word("描く")])
    assert len(manifest["words"][0]["examples"]) == 3


def test_no_size_limit_only_bypasses_web_cap(tmp_path, cli, monkeypatch, capsys):
    run, _, output = cli
    episode = local_episode(tmp_path, "dialogue", (1000, 2000, "A match!"))
    monkeypatch.setattr(builder, "MAX_ZIP_BYTES", 5)
    with pytest.raises(SystemExit, match="1"):
        run(*episode)
    assert "50 MiB" in capsys.readouterr().err and not output.exists()
    run(*episode, "--no-size-limit")
    monkeypatch.setattr(builder, "MAX_UNCOMPRESSED_BYTES", 5)
    with pytest.raises(SystemExit, match="1"):
        run(*episode, "--no-size-limit")
    assert "60 MiB" in capsys.readouterr().err and output.exists()


def test_archive_entry_cap_applies_before_encoding(tmp_path, cli, monkeypatch, capsys):
    run, commands, output = cli
    episode = local_episode(tmp_path, "dialogue", (1000, 2000, "Match once."), (3000, 4000, "Match twice."))
    monkeypatch.setattr(builder, "MAX_ARCHIVE_ENTRIES", 4)
    with pytest.raises(SystemExit, match="1"):
        run(*episode, "--no-size-limit")
    assert "Too many matching cues" in capsys.readouterr().err
    assert commands == [] and not output.exists()


def test_bulk_import_can_install_clip_zip(settings, tmp_path, cli):
    run, _, output = cli
    episode = local_episode(tmp_path, "dialogue", (1000, 2000, "A match!"))
    manifest, _ = run(*episode)
    assert bulk_import.main([str(output)]) == 0
    audio = manifest["words"][0]["examples"][0]["media"]["audio"]
    assert (settings.DATA_DIR / "media" / "clips" / "clip-test" / audio).read_bytes() == b"mock media"
    with connect() as conn:
        assert conn.execute("SELECT name FROM decks WHERE id = 'clip-test'").fetchone()[0] == "Clip test"


def test_video_flag_packages_mobile_mp4_once_per_shared_scene(tmp_path, cli):
    run, commands, _ = cli
    episode = local_episode(tmp_path, "episode", (2500, 5500, "The perfect match."))
    manifest, members = run(*episode, "--include-video", words=[word("perfect"), word("match")])
    video = manifest["words"][0]["examples"][0]["media"]["video"]
    assert video == manifest["words"][1]["examples"][0]["media"]["video"]
    assert video.endswith(".mp4") and members.count(video) == 1
    encode, = [command for command in commands if command[-1].endswith(".mp4")]
    assert encode[encode.index("-ss") + 1] == "2.500"
    assert encode[encode.index("-t") + 1] == "3.000"
    assert {"libx264", "yuv420p", "aac", "+faststart"} <= set(encode)


def test_video_flag_enforces_archive_entry_cap_before_encoding(tmp_path, cli, monkeypatch):
    run, commands, _ = cli
    monkeypatch.setattr(builder, "MAX_ARCHIVE_ENTRIES", 6)
    episode = local_episode(tmp_path, "episode", (0, 1000, "Match."), (2000, 3000, "Match again."))
    with pytest.raises(SystemExit, match="1"):
        run(*episode, "--include-video")
    assert commands == []


def test_episode_credits_travel_with_each_example(tmp_path, cli):
    run, _, _ = cli
    _, video, _, subtitle = local_episode(tmp_path, "film", (1000, 2000, "A match!"))
    credits = {"attribution": "Example Film · CC BY 3.0 · excerpt and translation",
               "source_url": "https://example.org/film", "license_url": "https://creativecommons.org/licenses/by/3.0/"}
    path = write_json(tmp_path / "film.json", [dict(video=video.name, srt=subtitle.name, **credits)])
    manifest, _ = run("--episodes-manifest", path)
    meta = manifest["words"][0]["examples"][0]["source_meta"]
    assert {field: meta.get(field) for field in credits} == credits
