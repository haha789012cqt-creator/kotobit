"""Local browser regressions. Start Vite, then run with pytest and Playwright (Chrome channel)."""
import base64
import os
from urllib.error import URLError
from urllib.request import urlopen

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")
expect = playwright_api.expect


URL = os.getenv("KOTOBIT_TEST_URL", "http://127.0.0.1:5187")
FIXTURES = """
window.calls = []
window.canRead = new URLSearchParams(location.search).get('read') !== 'off'
window.allowCopy = true
Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })
const copyWithSelection = document.execCommand.bind(document)
document.execCommand = command => {
  if (command !== 'copy' || !window.allowCopy) return false
  const field = document.activeElement
  window.copied = field.value.slice(field.selectionStart, field.selectionEnd)
  return copyWithSelection(command)
}
const historyText = {source_lang: 'en', target_lang: 'zh', translation: '历史译文', notes: '', vocab: []}
const historyImage = {detected_lang: 'ja', original_text: '猫', translation: 'cat', notes: '', vocab: []}
const rows = [
  {id: 1, kind: 'translate', input_text: 'Old result', target_lang: 'zh', result: historyText},
  {id: 2, kind: 'image', input_text: '猫', target_lang: 'en', result: historyImage}
].map(row => ({...row, starred: false, thumbnail_url: null, created_at: '2026-01-01T00:00:00Z'}))
const originalFetch = fetch
window.fetch = async (input, options = {}) => {
  const url = new URL(input, location.href)
  if (!url.pathname.startsWith('/api/')) return originalFetch(input, options)
  const path = url.pathname.slice(4)
  window.calls.push(path)
  if (path === '/health') return Response.json({llm_configured: true})
  if (path === '/auth/me' && location.search.includes('profile=retry') && !window.profileRetried) {
    window.profileRetried = true
    return Response.json({}, {status: 503})
  }
  if (path === '/auth/me' && location.search.includes('profile=expired')) return Response.json({}, {status: 401})
  if (path === '/auth/me') return Response.json({id: 1, display_name: 'Learner', role_id: 'member',
    permissions: ['ai.translate', ...(location.search.includes('vision=off') ? [] : ['ai.vision']), ...(window.canRead ? ['vocab.read'] : [])],
    daily_ai_quota: -1, ai_used_today: 0, is_active: true, personal_deck_id: 'saved-u1'})
  if (path === '/ai/history') {
    const query = url.searchParams.get('q')
    if (query === 'delayed') {
      await new Promise(resolve => {window.releaseList = resolve})
      return Response.json({items: rows.slice(0, 1), total: 1})
    }
    if (query === 'cats') return Response.json({items: rows.slice(1), total: 1})
    return Response.json({items: rows, total: rows.length})
  }
  if (path === '/ai/translate') {
    const data = JSON.parse(options.body)
    const {text} = data
    window.lastTranslation = data
    if (text === 'Slow') await new Promise(resolve => {window.release = resolve})
    if (text === 'Failed') return Response.json({detail: 'Translation failed'}, {status: 502})
    const result = {...historyText, translation: '本次译文'}
    rows.unshift({...rows[0], id: 3, input_text: text, result,
      translation_options: {style: data.style, context: data.context}})
    return Response.json(result)
  }
  if (path === '/ai/translate-image') return Response.json(historyImage)
  if (path === '/nlp/analyze') return Response.json({tokens: []})
  if (path === '/words/lookup') return Response.json({word: {id: 9, text: url.searchParams.get('q'),
    meaning_zh: '词典释义', examples: []}, candidates: [], in_saved_deck: false})
  if (path === '/words/9/save') return Response.json({saved: true})
  if (path === '/tts/voices') return Response.json({en: [], ja: []})
  if (path === '/tts') return Response.json({detail: 'Offline'}, {status: 502})
  if (path === '/decks') return Response.json([])
  throw Error('Unexpected test API ' + path)
}
"""


@pytest.fixture(scope="module")
def browser():
    try:
        with urlopen(URL + "/@vite/client", timeout=2):
            pass
    except URLError:
        pytest.skip("Start the local Vite instance to run workbench browser tests")
    with playwright_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    context = browser.new_context()
    context.add_init_script(FIXTURES)
    page = context.new_page()
    page.set_default_timeout(3000)
    yield page
    context.close()


def test_editing_draft_keeps_translation_source_and_copy_feedback(page):
    page.goto(URL + "/#workbench")
    draft = page.get_by_placeholder("在这里输入或粘贴原文…")
    draft.fill("First word")
    page.get_by_role("button", name="开始翻译").click()
    result = page.locator(".work-result:visible")
    expect(result.get_by_role("heading", name="原文", exact=True)).to_be_visible()
    draft.fill("Another draft")
    expect(result.get_by_role("button", name="朗读并查询 First")).to_be_visible()
    expect(result).not_to_contain_text("Another draft")
    copy = result.get_by_role("button", name="复制译文", exact=True)
    copy.click()
    expect(result.get_by_role("status")).to_have_text("译文已复制")
    assert page.evaluate("window.copied") == "本次译文"
    page.evaluate("window.allowCopy = false")
    copy.click()
    expect(result.get_by_role("status")).to_contain_text("请选中译文手动复制")
    page.evaluate("""Object.defineProperty(navigator, 'clipboard', {
      value: {writeText: async text => {window.modernCopy = text}}})""")
    copy.click()
    expect(result.get_by_role("status")).to_have_text("译文已复制")
    assert page.evaluate("window.modernCopy") == "本次译文"


def test_older_request_and_error_cannot_replace_recalled_result(page):
    page.goto(URL + "/#workbench")
    draft = page.get_by_placeholder("在这里输入或粘贴原文…")
    draft.fill("Slow")
    page.get_by_role("button", name="开始翻译").click()
    page.wait_for_function("typeof window.release === 'function'")
    entry = page.locator(".history-card").filter(has_text="Old result")
    entry.click()
    result = page.locator(".work-result:visible")
    expect(result).to_contain_text("历史译文")
    page.evaluate("window.release()")
    expect(result).not_to_contain_text("本次译文")
    draft.fill("Failed")
    page.get_by_role("button", name="开始翻译").click()
    expect(result.get_by_role("alert")).to_be_visible()
    expect(page.locator(".history-card.selected")).to_have_count(0)
    entry.click()
    expect(result).to_contain_text("历史译文")
    expect(result.get_by_role("alert")).to_have_count(0)
    assert page.evaluate("window.calls.filter(x => x === '/ai/translate').length") == 2


def test_screenshot_history_uses_both_languages_and_local_dictionary(page):
    page.goto(URL + "/#workbench")
    page.locator(".history-card").filter(has_text="猫").click()
    result = page.locator(".work-result:visible")
    source = result.get_by_role("button", name="朗读并查询 猫")
    target = result.get_by_role("button", name="朗读并查询 cat")
    expect(source).to_be_visible()
    expect(target).to_be_visible()
    source.click()
    drawer = page.get_by_role("dialog", name="点词查词典")
    expect(drawer).to_contain_text("词典释义")
    drawer.get_by_role("button", name="收入生词本").click()
    expect(drawer.get_by_role("button", name="已在生词本")).to_be_visible()
    drawer.get_by_role("button", name="关闭词典").click()
    target.click()
    expect(drawer.locator(".lang-en")).to_be_visible()
    assert page.evaluate("window.calls.filter(x => x === '/ai/translate-image').length") == 0


def test_translation_only_permission_can_read_and_copy_plain_history(page):
    page.goto(URL + "/?read=off&vision=off#workbench")
    page.locator(".history-card").filter(has_text="猫").click()
    result = page.locator(".work-result:visible")
    expect(result).to_contain_text("cat")
    expect(page.get_by_role("button", name="识别并翻译")).to_be_disabled()
    expect(result.get_by_role("button", name="复制译文")).to_be_visible()
    expect(result.locator(".token")).to_have_count(0)
    assert page.evaluate("window.calls.every(x => !x.startsWith('/nlp') && x !== '/tts')") is True


def test_uploaded_screenshot_keeps_recognized_text_and_original_target(page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(URL + "/#workbench")
    page.get_by_role("button", name="截图翻译", exact=True).click()
    image_tab = page.locator(".work-grid:visible")
    image_tab.get_by_label("目标语言").select_option("en")
    image_tab.get_by_label("选择截图").set_input_files({
        "name": "fixture.png", "mimeType": "image/png",
        "buffer": base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jFSoAAAAASUVORK5CYII="),
    })
    image_tab.get_by_role("button", name="识别并翻译").click()
    result = image_tab.locator(".work-result")
    expect(result.get_by_role("button", name="朗读并查询 猫")).to_be_visible()
    image_tab.get_by_label("目标语言").select_option("zh")
    expect(result.get_by_role("button", name="朗读并查询 cat")).to_be_visible()
    result.get_by_role("button", name="复制译文").click()
    assert page.evaluate("window.copied") == "cat"
    assert page.evaluate("window.calls.filter(x => x === '/ai/translate-image').length") == 1


def test_late_history_search_cannot_replace_new_filter(page):
    page.goto(URL + "/#workbench")
    search = page.get_by_placeholder("搜索历史原文或译文…")
    search.fill("delayed")
    page.wait_for_function("typeof window.releaseList === 'function'")
    search.fill("cats")
    cards = page.locator(".history-card")
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text("猫")
    page.evaluate("window.releaseList()")
    expect(cards).to_contain_text("猫")


def test_initial_profile_error_can_retry_and_expired_session_shows_login(page):
    page.goto(URL + "/?profile=retry#workbench")
    expect(page.get_by_text("暂时无法确认登录状态。")).to_be_visible()
    page.get_by_role("button", name="重试").click()
    expect(page.get_by_role("button", name="开始翻译")).to_be_visible()
    page.goto(URL + "/?profile=expired#workbench")
    expect(page.get_by_role("heading", name="欢迎回来")).to_be_visible()

def test_context_and_preference_follow_result_and_history_without_another_translation(page):
    page.goto(URL + "/#workbench")
    source = page.get_by_placeholder("在这里输入或粘贴原文…")
    context = page.get_by_label("语境（选填）")
    style = page.get_by_label("翻译偏好")
    source.fill("もういい。")
    expect(style).to_have_value("natural")
    context.fill("兄妹争执刚结束。")
    style.select_option("literal")
    page.get_by_role("button", name="开始翻译").click()
    result = page.locator(".work-result:visible")
    expect(result).to_contain_text("本次译文")
    assert page.evaluate("window.lastTranslation.context") == "兄妹争执刚结束。"
    assert page.evaluate("window.lastTranslation.style") == "literal"
    context.fill("下一次的输入")
    style.select_option("natural")
    expect(result).to_contain_text("贴近原文")
    expect(result).to_contain_text("兄妹争执刚结束。")
    expect(result).not_to_contain_text("下一次的输入")
    page.locator(".history-card").filter(has_text="Old result").click()
    expect(context).to_have_value("")
    expect(style).to_have_value("natural")
    expect(result).to_contain_text("历史译文")
    expect(result).not_to_contain_text("贴近原文")
    page.locator(".history-card").filter(has_text="もういい。").click()
    expect(context).to_have_value("兄妹争执刚结束。")
    expect(style).to_have_value("literal")
    expect(result).to_contain_text("贴近原文")
    assert page.evaluate("window.calls.filter(p => p === '/ai/translate').length") == 1
