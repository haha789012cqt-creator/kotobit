"""Tap an actual word on a local Chromium/FastAPI/SQLite installation."""
import os

import pytest

from app.db import connect
from app.packs import import_pack_dict
from test_auth_rbac import PASSWORD, patch_user, register
from test_offline_dictionary import lexicon
from test_review_resume_browser import url

pytestmark = pytest.mark.skipif(os.getenv("KOTOBIT_BROWSER_TESTS")!="1",reason="Requires built frontend and Chrome")


def test_external_gloss_is_readable_and_only_a_writer_can_save(client,lexicon,url,admin_credentials):
    api=pytest.importorskip("playwright.sync_api")
    with connect() as db:
        import_pack_dict(db,{"schema":"kotobit-pack-v1","deck":{"id":"subtitle-lookup","name":"Subtitle lookup","lang":"en"},
              "words":[{"lang":"en","text":"sediment","meaning_zh":"沉积物","examples":[{"sentence":"Strata settle.","translation_zh":"地层沉降。"}]}]})
    _,other=register(client.app,"18217778062")
    patch_user(client,other,permissions_override=["vocab.read"])
    with api.sync_playwright() as pw, pw.chromium.launch(channel="chrome") as b:
        page=b.new_page(viewport={"width":390,"height":844})
        page.set_default_timeout(3500)
        page.route("**/api/tts",lambda r:r.fulfill(status=403,json={"detail":"Offline"}))
        for creds,can_write in [({"phone":other["phone"],"password":PASSWORD},False),(admin_credentials,True)]:
            assert page.context.request.post(url+"/api/auth/login",data=creds).ok
            page.goto(url+"/#vocab?deck=subtitle-lookup&word=sediment")
            page.reload()
            page.get_by_role("button",name="朗读并查询 Strata").click()
            drawer=page.get_by_role("dialog",name="点词查词典")
            api.expect(drawer).to_contain_text("离线词典")
            api.expect(drawer).to_contain_text("层，阶层")
            api.expect(drawer.get_by_role("link",name="中文维基词典贡献者")).to_have_attribute("href","https://zh.wiktionary.org/wiki/stratum")
            api.expect(drawer).to_contain_text("CC BY-SA 4.0")
            button=drawer.get_by_role("button",name="存为私人词条")
            if can_write:
                button.click()
                api.expect(drawer).to_contain_text("已存入生词本")
            else: api.expect(button).to_have_count(0)
            assert page.context.request.post(url+"/api/auth/logout").ok


def test_slow_candidate_cannot_replace_a_new_token_and_switched_account_cannot_save(client,lexicon,url,admin_credentials):
    api=pytest.importorskip("playwright.sync_api")
    with connect() as db:
        import_pack_dict(db,{"schema":"kotobit-pack-v1","deck":{"id":"lookup-races","name":"Fast lookup","lang":"en"},
            "words":[{"lang":"en","text":"bedrock","meaning_zh":"基岩","examples":[{"sentence":"Strat strata.","translation_zh":"测试"}]},
                     {"lang":"en","text":"stratified","meaning_zh":"另一条课程释义"}]})
        candidate=db.execute("select id from words where text='stratified'").fetchone()[0]
    _,other=register(client.app,"18217778064")
    patch_user(client,other,permissions_override=["vocab.read","vocab.write"])
    held=[]
    def delayed(route):
        held.append((route,route.fetch()))
    with api.sync_playwright() as pw, pw.chromium.launch(channel="chrome") as b:
        page=b.new_page(viewport={"width":390,"height":844})
        page.set_default_timeout(3500)
        page.add_init_script(f"""const native=fetch; window.fetch=(input,opts={{}})=>
          native(input,String(input).startsWith('/api/words/{candidate}?') ? {{...opts,signal:undefined}} : opts);""")
        page.route("**/api/tts",lambda r:r.fulfill(status=403,json={"detail":"Offline"}))
        assert page.context.request.post(url+"/api/auth/login",data=admin_credentials).ok
        page.goto(url+"/#vocab?deck=lookup-races&word=bedrock")
        page.get_by_role("button",name="朗读并查询 Strat",exact=True).click()
        drawer=page.get_by_role("dialog",name="点词查词典")
        page.route(f"**/api/words/{candidate}?*",delayed)
        drawer.get_by_role("button",name="stratified",exact=False).click()
        page.get_by_role("button",name="朗读并查询 strata",exact=True).press("Enter")
        api.expect(drawer).to_contain_text("层，阶层")
        route,response=held.pop()
        route.fulfill(response=response)
        api.expect(drawer).not_to_contain_text("另一条课程释义")
        assert page.context.request.post(url+"/api/auth/logout").ok
        assert page.context.request.post(url+"/api/auth/login",data={"phone":other["phone"],"password":PASSWORD}).ok
        with page.expect_response(lambda r:r.url.endswith("/api/words/dictionary/save")) as rejected:
            drawer.get_by_role("button",name="存为私人词条").click()
        assert rejected.value.status==409
        api.expect(drawer).to_have_count(0)
    with connect() as db:
        assert db.execute("SELECT count(*) FROM words WHERE text='stratum' AND owner_user_id IS NOT NULL").fetchone()[0]==0
