#!/usr/bin/env python3
"""Build 1,200+ high-frequency daily English & Japanese Kotobit packs (kotobit-pack-v1).

Combines open-source curated frequency wordlists (CET4 × OpenSubtitles spoken frequency for EN;
JLPT N5+N4 open-anki decks for JA) with async LLM enrichment for natural everyday example sentences.
Supports resumable JSONL caching and strict Pydantic validation against Kotobit's Pack schema.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR / "backend"))

from app.config import get_settings  # noqa: E402
from app.llm import extract_json_object  # noqa: E402
from app.packs import Pack  # noqa: E402

WORDLIST_DIR = Path("/tmp/kotobit-wordlists")
CET4_LINE = re.compile(r"^([A-Za-z][A-Za-z'-]{1,28})\s+(?:\[([^\]]+)\]\s*)?(.+)$")
POS_PREFIX = re.compile(r"^([a-zA-Z./&]+)\s*(.+)$")

# Skip trivial ultra-basic grammar tokens when ranking daily study vocabulary
EN_STOP = {
    "a", "an", "the", "i", "me", "my", "you", "your", "he", "him", "his", "she", "her",
    "it", "its", "we", "us", "our", "they", "them", "their", "am", "is", "are", "was", "were",
    "be", "been", "do", "does", "did", "to", "of", "in", "on", "at", "by", "for", "with",
    "from", "as", "or", "and", "but", "if", "not", "no", "yes", "ok", "oh", "ah", "hi", "hey",
    "mr", "mrs", "ms", "dr", "tv", "pm", "am",
}


def load_en_candidates(existing_texts: set[str], target_count: int) -> list[dict[str, str]]:
    freq: dict[str, int] = {}
    with (WORDLIST_DIR / "en_50k.txt").open(encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) == 2 and parts[1].isdigit():
                freq[parts[0].lower()] = int(parts[1])

    entries: list[tuple[int, dict[str, str]]] = []
    seen = set(existing_texts)
    with (WORDLIST_DIR / "cet4.txt").open(encoding="utf-8-sig", errors="ignore") as f:
        for raw in f:
            line = raw.strip()
            m = CET4_LINE.match(line)
            if not m:
                continue
            word, ipa, rest = m.group(1).strip(), (m.group(2) or "").strip(), m.group(3).strip()
            low = word.lower()
            if low in seen or low in EN_STOP or len(low) < 2:
                continue
            rank_score = freq.get(low, 0)
            if rank_score <= 0:
                continue
            seen.add(low)
            pos = ""
            zh = rest
            pm = POS_PREFIX.match(rest)
            if pm and len(pm.group(1)) <= 10 and "." in pm.group(1):
                pos = pm.group(1).strip()
                zh = pm.group(2).strip()
            entries.append((
                rank_score,
                {
                    "text": low,
                    "ipa": f"/{ipa}/" if ipa else "",
                    "pos": pos,
                    "meaning_hint": zh[:80],
                },
            ))
    entries.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in entries[:target_count]]


def load_ja_candidates(existing_texts: set[str], target_count: int) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    seen = set(existing_texts)
    for level, filename in [("N5", "n5.csv"), ("N4", "n4.csv"), ("N3", "n3.csv")]:
        with (WORDLIST_DIR / filename).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                expr = (row.get("expression") or "").strip()
                reading = (row.get("reading") or "").strip()
                meaning_en = (row.get("meaning") or "").strip()
                if not expr:
                    expr = reading
                # Skip ultra-short interjections or weird bracketed notes
                if not expr or expr in seen or len(expr) > 20 or "(" in expr or "（" in expr:
                    continue
                seen.add(expr)
                results.append({
                    "text": expr,
                    "reading": reading or expr,
                    "meaning_en": meaning_en[:100],
                    "level": level,
                })
                if len(results) >= target_count:
                    return results
    return results


def build_en_prompt(batch: list[dict[str, str]]) -> str:
    compact = [{"text": x["text"], "ipa": x["ipa"], "pos": x["pos"], "hint": x["meaning_hint"]} for x in batch]
    return (
        "You are a bilingual English-Chinese lexicographer. For EVERY word in the input list, output a JSON object "
        '{"items":[...]}.\n'
        "Each item MUST have exact string fields:\n"
        '- "text": exact input word\n'
        '- "reading": standard US IPA in /.../\n'
        '- "pitch_or_pos": concise POS like "v.", "n.", "adj.", "adv.", "v. / n."\n'
        '- "meaning_zh": crisp, natural Chinese meaning (2-18 chars, separate senses with "；")\n'
        '- "register_tag": one of "daily", "casual", "business"\n'
        '- "source_type": one of "real_life", "drama"\n'
        '- "source_title": short 2-6 char Chinese scene tag like "日常聊天", "职场沟通", "出行问路", "朋友聚会", "咖啡点单", "美剧口语"\n'
        '- "sentence": ONE vivid, natural everyday spoken English sentence (8-18 words) using the word naturally\n'
        '- "translation_zh": natural Chinese translation of the sentence\n'
        "Output ONLY valid JSON. Do not skip any input word.\n"
        f"Input: {json.dumps(compact, ensure_ascii=False)}"
    )


def build_ja_prompt(batch: list[dict[str, str]]) -> str:
    compact = [{"text": x["text"], "reading": x["reading"], "en": x["meaning_en"], "level": x["level"]} for x in batch]
    return (
        "You are a bilingual Japanese-Chinese lexicographer. For EVERY Japanese word in the input list, output a JSON object "
        '{"items":[...]}.\n'
        "Each item MUST have exact string fields:\n"
        '- "text": exact input word\n'
        '- "reading": accurate hiragana/katakana reading (keep input reading unless clearly wrong)\n'
        '- "pitch_or_pos": concise POS + Tokyo pitch if known, like "名 [0]", "動 [2]", "形 [1]", "副 [0]"\n'
        '- "meaning_zh": crisp, natural Chinese meaning (2-18 chars, separate senses with "；")\n'
        '- "register_tag": one of "daily", "casual", "polite"\n'
        '- "source_type": one of "real_life", "drama", "anime"\n'
        '- "source_title": short 2-6 char Chinese scene tag like "日常对话", "电车通勤", "餐厅点单", "职场交流", "日剧对话", "朋友闲聊"\n'
        '- "sentence": ONE vivid, natural everyday Japanese sentence (10-28 chars) using the word naturally\n'
        '- "translation_zh": natural Chinese translation of the sentence\n'
        "Output ONLY valid JSON. Do not skip any input word.\n"
        f"Input: {json.dumps(compact, ensure_ascii=False)}"
    )


async def enrich_batch(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    lang: str,
    batch_idx: int,
    batch: list[dict[str, str]],
    base_url: str,
    api_key: str,
    model: str,
) -> list[dict[str, Any]]:
    prompt = build_en_prompt(batch) if lang == "en" else build_ja_prompt(batch)
    expected = {item["text"]: item for item in batch}
    for attempt in range(4):
        async with sem:
            try:
                resp = await client.post(
                    f"{base_url.rstrip('/')}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model,
                        "max_tokens": 6000,
                        "messages": [
                            {"role": "system", "content": "Output ONLY a single valid JSON object. No markdown fences."},
                            {"role": "user", "content": prompt},
                        ],
                    },
                    timeout=90.0,
                )
                resp.raise_for_status()
                raw = resp.json()["choices"][0]["message"]["content"]
                obj = extract_json_object(raw)
                items = obj.get("items")
                if not isinstance(items, list):
                    raise ValueError("Missing items list")
                cleaned: list[dict[str, Any]] = []
                got: set[str] = set()
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    text = str(it.get("text", "")).strip()
                    if text not in expected or text in got:
                        continue
                    sent = str(it.get("sentence", "")).strip()
                    zh_tr = str(it.get("translation_zh", "")).strip()
                    meaning = str(it.get("meaning_zh", "")).strip()
                    if not sent or not zh_tr or not meaning:
                        continue
                    src = expected[text]
                    stype = str(it.get("source_type", "real_life")).strip()
                    if stype not in {"real_life", "drama", "anime", "text"}:
                        stype = "real_life"
                    reg = str(it.get("register_tag", "daily")).strip() or "daily"
                    reading = str(it.get("reading", "")).strip() or src.get("reading") or src.get("ipa", "")
                    pos = str(it.get("pitch_or_pos", "")).strip() or src.get("pos", "")
                    title = str(it.get("source_title", "日常场景")).strip() or "日常场景"
                    tags = ["高频"]
                    if lang == "ja" and src.get("level"):
                        tags.insert(0, src["level"])
                    elif lang == "en":
                        tags.insert(0, "日常核心")
                    cleaned.append({
                        "lang": lang,
                        "text": text,
                        "reading": reading,
                        "pitch_or_pos": pos,
                        "meaning_zh": meaning,
                        "meaning_en": src.get("meaning_en", ""),
                        "register_tag": reg,
                        "tags": tags,
                        "examples": [{
                            "external_key": f"hf-{lang}-{batch_idx:03d}-{len(cleaned):02d}",
                            "source_type": stype,
                            "source_title": title,
                            "sentence": sent,
                            "translation_zh": zh_tr,
                            "source_meta": {"register": reg},
                        }],
                    })
                    got.add(text)
                if len(cleaned) >= max(1, int(len(batch) * 0.85)):
                    return cleaned
                raise ValueError(f"Only got {len(cleaned)}/{len(batch)} items")
            except Exception as exc:
                if attempt == 3:
                    print(f"[{lang}] Batch {batch_idx} FAILED after 4 attempts: {exc}", flush=True)
                    return []
                await asyncio.sleep(1.5 * (attempt + 1))
    return []


async def build_lang(lang: str, target_new: int, batch_size: int, concurrency: int) -> Path:
    settings = get_settings()
    base_url = settings.LLM_BASE_URL
    api_key = settings.LLM_API_KEY.get_secret_value()
    model = settings.LLM_TEXT_MODEL

    seed_file = PROJECT_DIR / "backend" / "seed" / ("en_core_pack.json" if lang == "en" else "ja_core_pack.json")
    seed_data = json.loads(seed_file.read_text(encoding="utf-8"))
    starter_words: list[dict[str, Any]] = seed_data["words"]
    existing_texts = {w["text"].lower() if lang == "en" else w["text"] for w in starter_words}

    cache_path = WORDLIST_DIR / f"cache_{lang}.jsonl"
    cached_by_text: dict[str, dict[str, Any]] = {}
    if cache_path.is_file():
        for line in cache_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            cached_by_text[item["text"]] = item

    # Request a small buffer (+40) so even if a few rare items drop we still exceed target_new
    candidates = (
        load_en_candidates(existing_texts, target_new + 40)
        if lang == "en"
        else load_ja_candidates(existing_texts, target_new + 40)
    )
    todo = [c for c in candidates if c["text"] not in cached_by_text]
    print(f"[{lang}] Starter={len(starter_words)}, Cached={len(cached_by_text)}, Todo={len(todo)}", flush=True)

    batches = [todo[i:i + batch_size] for i in range(0, len(todo), batch_size)]
    sem = asyncio.Semaphore(concurrency)
    t0 = time.time()

    async with httpx.AsyncClient() as client:
        tasks = [
            asyncio.create_task(enrich_batch(client, sem, lang, idx, batch, base_url, api_key, model))
            for idx, batch in enumerate(batches)
        ]
        done_batches = 0
        with cache_path.open("a", encoding="utf-8") as cf:
            for coro in asyncio.as_completed(tasks):
                res = await coro
                done_batches += 1
                for item in res:
                    cached_by_text[item["text"]] = item
                    cf.write(json.dumps(item, ensure_ascii=False) + "\n")
                cf.flush()
                if done_batches % 5 == 0 or done_batches == len(batches):
                    print(
                        f"[{lang}] Progress: {done_batches}/{len(batches)} batches | "
                        f"total_enriched={len(cached_by_text)} | elapsed={time.time() - t0:.1f}s",
                        flush=True,
                    )

    # Preserve frequency/JLPT order
    ordered_enriched = [cached_by_text[c["text"]] for c in candidates if c["text"] in cached_by_text][:target_new]
    # Re-assign clean sequential external_keys to avoid any collision across runs
    for idx, word in enumerate(ordered_enriched, start=1):
        word["examples"][0]["external_key"] = f"hf-{lang}-{idx:04d}"

    all_words = starter_words + ordered_enriched
    if lang == "en":
        deck = {
            "id": "en-core-starter",
            "name": "英语高频语境核心词",
            "lang": "en",
            "category": "basic",
            "description": f"精选 {len(all_words)} 个日常与影视最高频英语实用词及短语（基于口语词频排序），每词配有地道例句与音标。",
            "meta": {"word_count": len(all_words), "source": "OpenSubtitles Spoken Frequency × CET4 Core"},
        }
        out_path = PROJECT_DIR / "packs" / "en_highfreq_pack.json"
    else:
        deck = {
            "id": "ja-core-starter",
            "name": "日语高频语境核心词",
            "lang": "ja",
            "category": "basic",
            "description": f"精选 {len(all_words)} 个日常最高频日语核心词（覆盖 JLPT N5–N4 及实用口语），标注假名、声调与场景例句。",
            "meta": {"word_count": len(all_words), "source": "JLPT N5-N4 Open Core"},
        }
        out_path = PROJECT_DIR / "packs" / "ja_highfreq_pack.json"

    pack_dict = {"schema": "kotobit-pack-v1", "deck": deck, "words": all_words}
    Pack.model_validate(pack_dict)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(pack_dict, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[{lang}] VALIDATED & SAVED {out_path} ({len(all_words)} words, {out_path.stat().st_size / 1024:.1f} KB)", flush=True)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lang", choices=["en", "ja", "both"], default="both")
    parser.add_argument("--count", type=int, default=1200)
    parser.add_argument("--batch-size", type=int, default=25)
    parser.add_argument("--concurrency", type=int, default=14)
    args = parser.parse_args()
    os.environ.setdefault("NO_PROXY", "*")
    os.environ.setdefault("no_proxy", "*")

    async def runner() -> None:
        if args.lang in ("en", "both"):
            await build_lang("en", args.count, args.batch_size, args.concurrency)
        if args.lang in ("ja", "both"):
            await build_lang("ja", args.count, args.batch_size, args.concurrency)

    asyncio.run(runner())


if __name__ == "__main__":
    main()
