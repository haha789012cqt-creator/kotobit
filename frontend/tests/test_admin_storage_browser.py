from test_workbench_browser import URL,browser,expect


def test_admin_sees_actual_disk_headroom_and_can_refresh_it(browser):
    page = browser.new_page(viewport={"width":390,"height":840})
    values = {"free_bytes": 3*2**30, "reserve_bytes": 2*2**30, "media_available_bytes": 2**30}
    page.route("**/api/**", lambda route: route.fulfill(json=({
        "/api/auth/me": {"id":1,"role_id":"admin","permissions":[],"daily_ai_quota":0},
        "/api/health":{"llm_configured":False}, "/api/tts/voices":{"ja":[],"en":[]},
        "/api/admin/storage":values,
    }).get(route.request.url.split("?")[0].replace(URL, ""), [])))
    try:
        page.goto(URL + "/#admin")
        panel = page.get_by_role("region",name="媒体存储")
        expect(panel).to_be_visible()
        for value in ("3 GiB", "2 GiB", "1 GiB"):
            expect(panel.get_by_text(value, exact=True)).to_be_visible()
        values.update(free_bytes=2**30, media_available_bytes=0)
        panel.get_by_role("button",name="刷新容量").click()
        expect(panel.get_by_text("0 B",exact=True)).to_be_visible()
        expect(panel).to_contain_text("已暂停")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        page.close()
