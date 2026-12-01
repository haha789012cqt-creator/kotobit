"""Read indexed word forms from optional, immutable, separately installed dictionary files."""
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections.abc import Iterator
from contextlib import closing, contextmanager
from urllib.parse import quote

from .config import get_settings
from .schemas import DictionaryCredit, DictionaryEntry, DictionaryId, DictionaryMatch, DictionarySense, Lang

KATAKANA = str.maketrans({n: n - 0x60 for n in range(0x30A1, 0x30F7)})
KANA = re.compile(r"[ぁ-ゖァ-ヺ][ぁ-ゖゝゞァ-ヺヽヾー]*")
FILES: dict[DictionaryId, str] = {"zhwiktionary": "zhwiktionary.sqlite3", "ecdict": "ecdict.sqlite3"}
ECDICT_URL = "https://github.com/skywind3000/ECDICT"
ECDICT_COMMIT = "39cfb9672c0906b63569e0453c2e6abfb9ab182a"
COLUMNS = "e.id,e.lang,e.headword,e.reading,e.reading_key,e.senses_json"
MAX_ENTRIES = 8
MAX_SENSES = 16


def form_key(lang: Lang, value: str) -> str:
    value = unicodedata.normalize("NFKC", value).strip()
    return value.casefold() if lang == "en" else value.translate(KATAKANA)


def reading_hint(lang: Lang, value: str | None) -> str:
    normalized = form_key(lang, value) if value and lang == "ja" and len(value) <= 200 else ""
    return normalized if KANA.fullmatch(normalized) else ""


def _credit(source: DictionaryId, word: str) -> DictionaryCredit:
    if source == "ecdict":
        return DictionaryCredit(attribution="skywind3000 与 ECDICT 贡献者 · Copyright (c) 2025 Linwei", url=ECDICT_URL,
            license="MIT", license_url=f"{ECDICT_URL}/blob/{ECDICT_COMMIT}/LICENSE", dataset=f"ECDICT {ECDICT_COMMIT[:12]}")
    return DictionaryCredit(attribution="中文维基词典贡献者", url="https://zh.wiktionary.org/wiki/" + quote(word, safe=""),
        license="CC BY-SA 4.0", license_url="https://creativecommons.org/licenses/by-sa/4.0/", dataset="Kaikki/Wiktextract 2026-11-01")


def _entry(row: sqlite3.Row, source: DictionaryId, match: DictionaryMatch, mismatch: bool = False) -> DictionaryEntry | None:
    head, lang, reading = row["headword"], row["lang"], row["reading"] or ""
    raw = row["senses_json"]
    if (type(row["id"]) is not int or row["id"] <= 0 or lang not in {"en","ja"} or (source == "ecdict" and lang != "en")
        or not isinstance(head, str) or not head.strip() or len(head) > 200 or not isinstance(reading, str)
        or not isinstance(raw, str) or len(raw) > 256_000):
        return None
    try:
        items = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(items, list):
        return None
    senses = []
    for item in items:
        if not isinstance(item, dict):
            continue
        pos, gloss = item.get("pos"), item.get("gloss")
        if isinstance(pos, str) and isinstance(gloss, str) and gloss.strip():
            senses.append(DictionarySense(pos=pos.strip()[:100], gloss=gloss.strip()[:5000]))
        if len(senses) == MAX_SENSES:
            break
    if not senses:
        return None
    credit = _credit(source, head)
    identity = [source, row["id"], lang, head, reading, raw, credit.model_dump()]
    digest = hashlib.sha256(json.dumps(identity, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return DictionaryEntry(id=row["id"], source_id=source, lang=lang, headword=head, reading=reading, senses=senses,
                           credit=credit, fingerprint=digest, match=match, different_reading=mismatch)


@contextmanager
def _open(source: DictionaryId) -> Iterator[sqlite3.Connection]:
    path = get_settings().DATA_DIR / "dictionaries" / FILES[source]
    uri = path.absolute().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as conn:
        conn.row_factory = sqlite3.Row
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024 * 1024)
        conn.execute("PRAGMA trusted_schema=OFF")
        if conn.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise ValueError("Unsupported dictionary version")
        form_columns = {r["name"]:r["pk"] for r in conn.execute("PRAGMA table_info(forms)")}
        if ([form_columns.get(name) for name in ("lang", "form", "entry_id")] != [1, 2, 3]
                or "rank" not in form_columns):
            raise ValueError("Dictionary requires the indexed forms schema")
        yield conn


def _english_forms(entries: list[DictionaryEntry], lemmas: list[str]) -> list[DictionaryEntry]:
    # A headword can be a pure cross-reference (went → go). Prefer the verified base in that case,
    # while preserving genuine separate homographs such as saw / see as distinct choices.
    direct = next((e for e in entries if e.match == "headword" and len(e.senses) == 1), None)
    for entry in entries:
        if entry.match != "form":
            continue
        base = form_key("en", entry.headword)
        gloss = direct.senses[0].gloss.casefold().replace(" ", "") if direct else ""
        if base in lemmas or (direct and gloss.removesuffix("。") in {
            base + suffix for suffix in ("的过去式", "的過去式", "的过去分词", "的過去分詞", "的复数", "的複數", "的复数形式", "的複數形式")
        }):
            return [entry, *(e for e in entries if e.id != entry.id)]
    return entries


def _matches(conn: sqlite3.Connection, source: DictionaryId, lang: Lang, keys: list[str], hint: str) -> list[DictionaryEntry]:
    passes = [(keys, False)]
    if lang == "ja":
        passes.append((list(dict.fromkeys([*keys, *([hint] if hint else [])])), True))
    for values, phonetic in passes:
        for index, key in enumerate(values):
            if phonetic and not KANA.fullmatch(key):
                continue
            ranks = "f.rank=2" if phonetic else "f.rank IN (0,1)"
            rows = conn.execute(f"""SELECT {COLUMNS},f.rank FROM forms f JOIN entries e ON e.id=f.entry_id
                WHERE f.lang=? AND f.form=? AND e.lang=? AND {ranks}
                ORDER BY f.rank,(?<>'' AND e.reading_key=?) DESC,e.id LIMIT ?""",
                                (lang, key, lang, hint, hint, 3 * MAX_ENTRIES))
            result = []
            for row in rows:
                match: DictionaryMatch = "reading" if phonetic else "lemma" if index else "form" if row["rank"] else "headword"
                mismatch = bool(hint and match == "headword" and row["reading_key"] and row["reading_key"] != hint)
                entry = _entry(row, source, match, mismatch)
                if entry is not None:
                    result.append((entry, bool(hint and row["reading_key"] == hint)))
            if result:
                matching = [e for e, same in result if same]
                entries = matching or [e for e, _ in result]
                if lang == "en":
                    entries = _english_forms(entries, keys[1:])
                return entries[:MAX_ENTRIES]
    return []


def lookup(lang: Lang, surface: str, lemmas: list[str], reading: str | None) -> list[DictionaryEntry]:
    keys = list(dict.fromkeys(form_key(lang, s) for s in [surface, *lemmas] if s.strip() and len(s) <= 200))
    if not keys:
        return []
    sources: list[DictionaryId] = ["ecdict", "zhwiktionary"] if lang == "en" else ["zhwiktionary"]
    for source in sources:
        try:
            with _open(source) as conn:
                matches = _matches(conn, source, lang, keys, reading_hint(lang, reading))
                if matches:
                    return matches
        except (OSError, sqlite3.Error, ValueError):
            continue
    return []


def by_id(source: DictionaryId, entry_id: int) -> DictionaryEntry | None:
    try:
        with _open(source) as conn:
            row = conn.execute(f"SELECT {COLUMNS} FROM entries e WHERE e.id=?", (entry_id,)).fetchone()
            return _entry(row, source, "headword") if row is not None else None
    except (OSError, sqlite3.Error, ValueError):
        return None
