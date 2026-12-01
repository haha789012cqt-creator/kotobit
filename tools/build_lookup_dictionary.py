#!/usr/bin/env python3
"""Build an optional read-only lookup index from Chinese Wiktionary or ECDICT."""
import argparse
import csv
import gzip
import hashlib
import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

HAN = re.compile(r"[\u3400-\u9fff\U00020000-\U0002fa1f]")
KANA = re.compile(r"[ぁ-ゖァ-ヺー・ ]+")
FORMS = {
    "alternative", "past", "present", "plural", "singular", "participle", "gerund", "comparative",
    "superlative", "third-person", "infinitive", "continuative", "imperative", "formal", "negative",
    "causative", "passive", "conditional", "hypothetical", "potential", "volitional", "attributive",
}
REGISTER = {"vulgar":"粗俗", "derogatory":"貶義", "offensive":"冒犯用語", "slang":"俚語",
            "archaic":"古語", "obsolete":"已廢棄", "colloquial":"口語", "honorific":"敬語", "humble":"謙讓語"}
SCHEMA = """
CREATE TABLE entries (
    id INTEGER PRIMARY KEY, lang TEXT NOT NULL, headword TEXT NOT NULL, reading TEXT NOT NULL,
    reading_key TEXT NOT NULL, senses_json TEXT NOT NULL, UNIQUE(lang,headword,reading)
);
CREATE TABLE forms (
    lang TEXT NOT NULL, form TEXT NOT NULL, entry_id INTEGER NOT NULL REFERENCES entries(id),
    rank INTEGER NOT NULL, PRIMARY KEY(lang,form,entry_id)
) WITHOUT ROWID;
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
PRAGMA user_version=1;
"""


def key(text: str, lang: str) -> str:
    value = unicodedata.normalize("NFKC", text).strip()
    if lang == "en":
        return value.casefold()
    return "".join(chr(ord(char)-96) if "ァ" <= char <= "ヶ" else char for char in value)


def japanese_reading(head: str, forms: list[dict]) -> str:
    if KANA.fullmatch(head):
        return head
    for form in forms:
        if form.get("form") != head or "canonical" not in form.get("tags", []) or not form.get("ruby"):
            continue
        cursor, parts = 0, []
        for surface, reading in form["ruby"]:
            start = head.find(surface, cursor)
            if start < 0 or not reading:
                break
            parts.extend((head[cursor:start], reading))
            cursor = start + len(surface)
        else:
            result = "".join(parts) + head[cursor:]
            if KANA.fullmatch(result):
                return result
    return ""


def english_ipa(sounds: list[dict]) -> str:
    options = []
    for position, sound in enumerate(sounds):
        ipa = sound.get("ipa")
        if not isinstance(ipa, str) or not 0 < len(ipa) <= 200:
            continue
        tags = set(sound.get("tags", []))
        options.append((bool(tags & {"obsolete", "archaic"}), not bool(tags & {"US", "General-American", "American"}), position, ipa))
    return min(options)[-1] if options else ""



LEGACY_POS = {"名":"名詞", "自五":"五段自動詞", "他五":"五段他動詞", "自一":"一段自動詞",
              "他一":"一段他動詞", "副":"副詞", "形":"形容詞", "形動":"形容動詞", "接":"接續詞"}
LEGACY_HEAD = re.compile(r"^([^【\n]+)【([ぁ-ゖァ-ヺー・]+)】\s*(.*)$", re.DOTALL)
NUMBERED = re.compile(r"^\d+[.．、)]\s*(.+)$")
EN_POS = {"n":"名词", "v":"动词", "vt":"及物动词", "vi":"不及物动词", "a":"形容词", "adj":"形容词",
          "ad":"副词", "adv":"副词", "prep":"介词", "pron":"代词", "num":"数词", "conj":"连词",
          "interj":"感叹词", "int":"感叹词", "art":"冠词", "pl":"复数"}
EN_PREFIX = re.compile(r"^([a-z]+)\.\s*(.*)$", re.IGNORECASE)


def legacy_gloss(headword: str, gloss: str) -> tuple[str, str, list[str]] | None:
    """Older pages sometimes put an explicitly marked reading, numbered senses and examples in one field."""
    match = LEGACY_HEAD.match(gloss.strip())
    if not match or match[1].strip() != headword:
        return None
    lines = [line.strip() for line in match[3].splitlines() if line.strip()]
    pos = LEGACY_POS.get(lines[0]) if lines else None
    if pos:
        lines.pop(0)
    numbered = [number[1] for line in lines if (number := NUMBERED.match(line)) and HAN.search(number[1])]
    glosses = numbered or [line for line in lines if HAN.search(line)][:1]
    return (match[2], pos or "詞義", glosses) if glosses else None


def meanings(record: dict) -> tuple[list[dict[str, str]], str]:
    pos = record.get("pos_title") or record.get("pos") or "詞義"
    if pos == "unknown":
        pos = "詞義"
    result = []
    marked_readings = set()
    for sense in record.get("senses", []):
        tags = set(sense.get("tags", []))
        if "no-gloss" in tags:
            continue
        parts = [g for g in sense.get("glosses", []) if isinstance(g, str) and g.strip()]
        old = legacy_gloss(record["word"], parts[0]) if len(parts) == 1 else None
        if old:
            reading, sense_pos, glosses = old
            marked_readings.add(reading)
        else:
            sense_pos = pos
            glosses = ["；".join(dict.fromkeys(" ".join(g.split()) for g in parts))]
        for gloss in glosses:
            if not HAN.search(gloss):
                continue
            labels = [label for tag, label in REGISTER.items() if tag in tags]
            if labels:
                gloss = "（" + "、".join(labels) + "）" + gloss
            entry = {"pos": sense_pos, "gloss": gloss}
            if entry not in result:
                result.append(entry)
    return result, marked_readings.pop() if len(marked_readings) == 1 else ""


def save_entry(
    db: sqlite3.Connection, lang: str, head: str, reading: str,
    senses: list[dict[str, str]], aliases: dict[str, int],
) -> None:
    prior = db.execute("SELECT id,senses_json FROM entries WHERE lang=? AND headword=? AND reading=?",
                       (lang, head, reading)).fetchone()
    if prior:
        entry_id, stored = prior
        combined = json.loads(stored)
        previous_count = len(combined)
        combined.extend(item for item in senses if item not in combined)
        if len(combined) != previous_count:
            db.execute("UPDATE entries SET senses_json=? WHERE id=?",
                       (json.dumps(combined, ensure_ascii=False, separators=(",", ":")), entry_id))
    else:
        entry_id = db.execute("INSERT INTO entries(lang,headword,reading,reading_key,senses_json) VALUES(?,?,?,?,?)",
                              (lang, head, reading, key(reading, lang) if lang == "ja" else "",
                               json.dumps(senses, ensure_ascii=False, separators=(",", ":")))).lastrowid
    if lang == "ja" and reading:
        aliases.setdefault(key(reading, lang), 2)
    aliases[key(head, lang)] = 0
    db.executemany("""INSERT INTO forms(lang,form,entry_id,rank) VALUES(?,?,?,?)
                   ON CONFLICT(lang,form,entry_id) DO UPDATE SET rank=min(rank,excluded.rank)""",
                   [(lang, alias, entry_id, rank) for alias, rank in aliases.items()])


def add_wiktionary_record(db: sqlite3.Connection, record: dict) -> None:
    lang, head = record.get("lang_code"), record.get("word")
    if lang not in {"ja", "en"} or not isinstance(head, str) or not 0 < len(head.strip()) <= 200:
        return
    head = head.strip()
    senses, marked_reading = meanings(record)
    if not senses:
        return
    forms = record.get("forms", [])
    if lang == "ja":
        reading = japanese_reading(head, forms) or marked_reading
    else:
        reading = english_ipa(record.get("sounds", []))
    aliases = {}
    for form in forms:
        surface = form.get("form")
        tags = set(form.get("tags", []))
        if (isinstance(surface, str) and 0 < len(surface.strip()) <= 200 and tags & FORMS
                and not tags & {"romanization", "romanized", "class"} and surface.strip() not in {"-", "—", "?"}):
            aliases[key(surface, lang)] = 1
    save_entry(db, lang, head, reading, senses, aliases)


def add_ecdict_record(db: sqlite3.Connection, row: dict[str, str]) -> None:
    head = row["word"].strip()
    if not 0 < len(head) <= 200 or not re.search(r"[A-Za-z]", head):
        return
    senses = []
    for line in row["translation"].replace(r"\n", "\n").splitlines():
        gloss = " ".join(line.split())
        if not HAN.search(gloss):
            continue
        match = EN_PREFIX.match(gloss)
        pos = "词义"
        if match and match[1].lower() in EN_POS:
            pos, gloss = EN_POS[match[1].lower()], match[2]
        sense = {"pos": pos, "gloss": gloss}
        if sense not in senses:
            senses.append(sense)
    if not senses:
        return
    aliases = {}
    for variant in row.get("exchange", "").split("/"):
        tag, sep, forms = variant.partition(":")
        if sep and tag in {"p", "d", "i", "3", "r", "t", "s"}:
            for form in re.split(r"[,|]", forms):
                if 0 < len(form.strip()) <= 200:
                    aliases[key(form, "en")] = 1
    save_entry(db, "en", head, row.get("phonetic", "").strip(), senses, aliases)


def build(source: Path, output: Path, snapshot: str, source_type: str) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as data:
        digest = hashlib.file_digest(data, "sha256").hexdigest()
    with TemporaryDirectory(prefix=".dictionary-", dir=output.parent) as temp:
        stage = Path(temp) / "dictionary.sqlite3"
        with closing(sqlite3.connect(stage)) as db, db:
            db.execute("PRAGMA journal_mode=off")  # The build is isolated and only published after validation.
            db.executescript(SCHEMA)
            opener = gzip.open if source.suffix == ".gz" else open
            with opener(source, "rt", encoding="utf-8-sig", newline="") as records:
                if source_type == "ecdict":
                    for row in csv.DictReader(records):
                        add_ecdict_record(db, row)
                else:
                    for number, line in enumerate(records, 1):
                        if line.strip():
                            try:
                                add_wiktionary_record(db, json.loads(line))
                            except (ValueError, TypeError, KeyError) as error:
                                raise ValueError(f"Invalid dictionary record at line {number}") from error
            meta = {"snapshot": snapshot, "source_sha256": digest, "source_type": source_type}
            if source_type == "ecdict":
                meta.update(source="https://github.com/skywind3000/ECDICT", license="MIT",
                            attribution="ECDICT · skywind3000 与贡献者。Copyright (c) 2025 Linwei。本站整理中文释义、来源音标和项目标注的词形。",
                            license_notice=(Path(__file__).resolve().parents[1] / "packs/dictionaries/ECDICT-LICENSE.txt").read_text(encoding="utf-8"),
                            license_url=f"https://github.com/skywind3000/ECDICT/blob/{snapshot}/LICENSE")
            else:
                meta.update(source="https://kaikki.org/zhwiktionary/", license="CC BY-SA 4.0",
                            attribution="中文維基詞典貢獻者；Kaikki / Wiktextract 提取。本站整理詞頭、讀音、詞性、中文釋義和詞形索引。",
                            license_url="https://creativecommons.org/licenses/by-sa/4.0/")
            db.executemany("INSERT INTO metadata(key,value) VALUES(?,?)",meta.items())
            db.commit()
            db.execute("ANALYZE")
            db.commit()
            db.execute("VACUUM")
            if db.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                raise ValueError("Lookup dictionary did not pass SQLite integrity_check")
            counts = db.execute("SELECT lang,count(*),count(distinct headword) FROM entries GROUP BY lang").fetchall()
            if not counts:
                raise ValueError("No English or Japanese entries with Chinese definitions")
        stage.replace(output)
    for lang, entries, heads in counts:
        print(f"{lang}: {entries} entries, {heads} distinct headwords")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Wiktextract JSONL (optionally gzipped) or ECDICT CSV")
    parser.add_argument("output", type=Path, help="destination SQLite database")
    parser.add_argument("--snapshot", required=True, help="Wikimedia dump date or ECDICT commit")
    parser.add_argument("--source-type", choices=("zhwiktionary", "ecdict"), default="zhwiktionary")
    args = parser.parse_args()
    build(args.source, args.output, args.snapshot, args.source_type)
