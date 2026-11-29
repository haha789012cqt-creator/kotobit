import logging
import re
import unicodedata
from functools import cache
from threading import Lock
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from fugashi import Tagger

logger = logging.getLogger(__name__)
KANJI = re.compile(r"[\u4e00-\u9fff]")
KANA = re.compile(r"[ぁ-ゖァ-ヺー・ヽヾ\uff66-\uff9f]+")
EN_WORD = r"[^\W_]+(?:['’\-‐‑][^\W_]+)*"
EN_TOKENS = re.compile(rf"{EN_WORD}|\s+|.", re.DOTALL)
JA_FALLBACK = re.compile(rf"[\u4e00-\u9fff々]+|{KANA.pattern}|[A-Za-z0-9]+|\s+|.", re.DOTALL)
TAGGER_LOCK = Lock()


class Token(TypedDict):
    surface: str
    reading: str
    lemma: str
    pos: str
    is_word: bool
    has_kanji: bool


def _hiragana(value: str) -> str:
    return "".join(chr(ord(char) - 0x60) if "ァ" <= char <= "ヶ" or char in "ヽヾ" else char
                   for char in unicodedata.normalize("NFKC", value))


@cache
def _get_tagger() -> "Tagger | None":
    try:
        from fugashi import Tagger

        return Tagger()
    except (ImportError, OSError, RuntimeError):
        logger.warning("Japanese dictionary unavailable; using basic tokenization")
        return None


def _token(surface: str, reading: str = "", lemma: str = "", pos: str = "") -> Token:
    return Token(surface=surface, reading=reading, lemma=lemma, pos=pos,
                 is_word=any(char.isalnum() for char in surface), has_kanji=bool(KANJI.search(surface)))


def _japanese_fallback(text: str) -> list[Token]:
    return [_token(span, reading=_hiragana(span) if KANA.fullmatch(span) and span != "・" else "",
                   lemma=span if any(char.isalnum() for char in span) else "")
            for span in JA_FALLBACK.findall(text)]


def _japanese_tokens(text: str) -> list[Token]:
    with TAGGER_LOCK:
        tagger = _get_tagger()
        if tagger is None:
            return _japanese_fallback(text)
        tokens = []
        cursor = 0
        for node in tagger(text):
            surface = node.surface
            start = text.find(surface, cursor)
            if start < 0:
                return _japanese_fallback(text)
            tokens.extend(_japanese_fallback(text[cursor:start]))
            cursor = start + len(surface)
            feature = node.feature
            reading = next((value for attr in ("kana", "pron")
                            if (value := getattr(feature, attr, None)) not in (None, "", "*")), "")
            if not reading and KANA.fullmatch(surface) and surface != "・":
                reading = surface
            lemma = getattr(feature, "lemma", None)
            pos = getattr(feature, "pos1", "")
            token = _token(surface, _hiragana(reading), lemma if lemma not in (None, "", "*") else surface, pos)
            if pos in ("補助記号", "記号", "空白") and not token["is_word"]:
                token.update(reading="", lemma="")
            tokens.append(token)
        tokens.extend(_japanese_fallback(text[cursor:]))
        return tokens


def analyze_text(text: str, lang: str) -> list[Token]:
    if lang == "ja":
        return _japanese_tokens(text)
    if lang == "en":
        return [_token(span, lemma=span.lower() if any(char.isalnum() for char in span) else "")
                for span in EN_TOKENS.findall(text)]
    raise ValueError("Unsupported language")
