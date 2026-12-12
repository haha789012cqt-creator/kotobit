"""Import and display of shared exam vocabulary."""

import json
import os
import re

import pytest
from app.config import PROJECT_DIR
from app.db import connect
from app.packs import Pack, import_pack_dict
from test_review_resume_browser import url as url  # noqa: PLC0414 - shared pytest fixture

BOOKS = PROJECT_DIR / "packs" / "exams"
LEVELS = {"N1", "N2", "N3", "N4", "CET4", "CET6", "IELTS", "TOEFL"}


def books():
    packs = [json.loads(f.read_text()) for f in sorted(BOOKS.glob("*.json"))]
    assert len(packs) == len(LEVELS)
    assert {p["deck"]["meta"]["exam"] for p in packs} == LEVELS
    return packs


def test_exam_terms_have_evidence_and_usable_context():
    seen = set()
    sentences = set()
    for obj in books():
        pack = Pack.model_validate(obj)
        assert pack.deck.category == "basic"
        jp = pack.deck.lang == "ja"
        for w in pack.words:
            key = (w.lang, w.text.casefold())
            assert key not in seen, key
            seen.add(key)
            assert w.lang == pack.deck.lang
            assert re.fullmatch("[ぁ-ゖー]+" if jp else "/[^/]+/", w.reading), key
            assert w.pitch_or_pos and re.search("[一-鿿]", w.meaning_zh)
            example = w.examples[0]
            assert example.sentence not in sentences, key
            sentences.add(example.sentence)
            m = example.source_meta
            assert m["collocation_zh"] and m["attribution"] and m["source_url"].startswith("https://")
            if jp:
                assert m["jlpt_row"] > 1
            else:
                assert m["exam_lists"] or m.get("sample")
            for s in (example.sentence, m["collocation"]):
                hit = w.text in s if jp else re.search(r"\b" + re.escape(w.text) + r"\b", s, re.IGNORECASE)
                assert hit, key
            for e in w.examples:
                assert e.source_meta["exam_deck"] == pack.deck.id and e.external_key
                assert re.search("[一-鿿]", e.translation_zh)
                if e.source_meta.get("episode"):
                    for lang, text in [("ja", e.sentence), ("zh", e.translation_zh)]:
                        (path,) = (PROJECT_DIR / "packs/series/anime-kosys").glob(
                            e.source_meta["episode"] + "-*." + lang + ".vtt"
                        )
                        assert e.source_meta["cue"] + "\n" + text in path.read_text()
                    assert e.source_meta["license_url"] == "https://creativecommons.org/licenses/by/4.0/"


def test_exam_import_preserves_shared_words_and_repeats_cleanly(client):
    packs = books()
    with connect() as db:
        seed = packs[0]["words"][0]
        shared = {
            "schema": "kotobit-pack-v1",
            "deck": {"id": "already-here", "name": "Existing", "lang": seed["lang"]},
            "words": [dict(seed, meaning_zh="保留的释义", examples=[])],
        }
        import_pack_dict(db, shared)
        row = db.execute("select * from words where text=? and lang=?", (seed["text"], seed["lang"])).fetchone()

        def counts():
            return [
                db.execute("select count(*) from " + table).fetchone()[0]
                for table in ("words", "examples", "deck_words")
            ]

        for attempt in range(2):
            for pack in packs:
                import_pack_dict(db, pack, keep_existing_words=True)
            if attempt == 0:
                first = counts()
        assert counts() == first
        assert db.execute("select * from words where id=?", (row["id"],)).fetchone() == row
        assert not db.execute("pragma foreign_key_check").fetchall()


@pytest.mark.skipif(os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Needs Chrome and a production bundle")
def test_exam_shelf_reaches_the_right_example_and_masks_hints(url, admin_credentials):
    pw = pytest.importorskip("playwright.sync_api")
    packs = books()
    with connect() as db:
        for p in packs:
            import_pack_dict(db, p, keep_existing_words=True)
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as b:
        page = b.new_page(viewport={"width": 360, "height": 810}, reduced_motion="reduce")
        page.set_default_timeout(6000)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#packs")
        page.get_by_role("button", name="考试专项", exact=False).click()
        page.wait_for_url("**/#packs?tab=exams")
        page.reload()
        cards = page.locator(".deck-card")
        pw.expect(cards).to_have_count(8)
        cards.filter(has_text="JLPT N4").get_by_role("link", name="学这本").click()
        pw.expect(page.get_by_role("heading", name="JLPT N4", exact=True)).to_be_visible()
        page.locator(".word-row").first.click()
        card = page.locator(".example-card").first
        hint = card.locator(".exam-phrase")
        hint.wait_for()
        assert "N4" in card.inner_text()
        card.get_by_text("选词依据", exact=True).click()
        assert "Open Anki" in card.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        card.get_by_role("button", name="藏中文").click()
        pw.expect(hint).to_be_hidden()
        card.get_by_role("button", name="盲听").click()
        pw.expect(card.locator(".example-sentence")).to_be_hidden()
