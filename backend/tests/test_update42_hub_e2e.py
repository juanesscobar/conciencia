"""Update 4.2 (P0): real browser E2E tests for the Workspace Hub (Playwright).

Covers: invalid auth, valid auth (hub-kind token), session refresh, logout, token revocation,
empty states and network error handling. Skips cleanly when no browser is available.
"""

import os
import threading

import pytest

from app.services import hub_server, mcp_http, workspace_registry

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def _launch(pw):
    try:
        if os.path.exists(EDGE):
            return pw.chromium.launch(executable_path=EDGE, headless=True)
        return pw.chromium.launch(headless=True)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"no browser available for E2E: {type(exc).__name__}")


@pytest.fixture
def hub(db, tmp_path, monkeypatch):
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CONCIENCIA_MCP_TOKEN", raising=False)
    import cli as cli_module

    server = hub_server.build_server(cli_module._make_session, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", server
    server.shutdown()
    server.server_close()


def _page(browser, token=None):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    if token is not None:
        page.add_init_script("sessionStorage.setItem('hub_token', %r);" % token)
    return ctx, page


def test_e2e_invalid_token_then_valid_then_logout_and_revocation(db, hub):
    from playwright.sync_api import sync_playwright

    base, _server = hub
    hub_token = mcp_http.create_token("hub-e2e", kind="hub")["token"]
    with sync_playwright() as pw:
        browser = _launch(pw)
        try:
            ctx, page = _page(browser)
            page.goto(base + "/", wait_until="domcontentloaded")
            assert page.is_visible("#login")
            assert not page.is_visible("#app")
            # invalid token -> inline 401 error, no data
            page.fill("#token", "not-a-valid-token")
            page.click("#loginBtn")
            page.wait_for_function("document.querySelector('#loginErr').textContent.includes('401')", timeout=10000)
            assert not page.is_visible("#app")

            # valid token -> dashboard visible, token kept in sessionStorage only
            page.fill("#token", hub_token)
            page.click("#loginBtn")
            page.wait_for_selector("#app", state="visible", timeout=10000)
            page.wait_for_selector("#v-home h1", timeout=10000)
            assert page.evaluate("sessionStorage.getItem('hub_token')") == hub_token
            assert page.evaluate("localStorage.getItem('hub_token')") is None

            # refresh keeps the session (sessionStorage)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("#app", state="visible", timeout=10000)
            assert "Home" in page.inner_text("#v-home h1")

            # logout returns to login and clears the token
            page.click("#logoutBtn")
            page.wait_for_selector("#login", state="visible", timeout=10000)
            assert page.evaluate("sessionStorage.getItem('hub_token')") is None
            assert not page.is_visible("#app")

            # revocation: log in again, revoke server-side, next API call -> 401 -> login
            page.fill("#token", hub_token)
            page.click("#loginBtn")
            page.wait_for_selector("#app", state="visible", timeout=10000)
            rows = [r for r in mcp_http.list_tokens() if r["label"] == "hub-e2e"]
            mcp_http.revoke_token(rows[-1]["id"])
            res = page.evaluate(
                "async () => { const r = await fetch('/api/hub/overview', {headers:{Authorization:'Bearer '+sessionStorage.getItem('hub_token')}}); return r.status; }"
            )
            assert res == 401
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("#login", state="visible", timeout=10000)
            assert not page.is_visible("#app")
            ctx.close()
        finally:
            browser.close()


def test_e2e_empty_states_and_mode_lang_switch(db, hub_isolated):
    from playwright.sync_api import sync_playwright

    base, _server = hub_isolated
    hub_token = mcp_http.create_token("hub-empty", kind="hub")["token"]
    with sync_playwright() as pw:
        browser = _launch(pw)
        try:
            ctx, page = _page(browser, token=hub_token)
            page.goto(base + "/", wait_until="domcontentloaded")
            page.wait_for_selector("#app", state="visible", timeout=10000)

            # empty states in Workspace / Connect (no roots, no devices, no backups)
            page.click('[data-view="workspace"]')
            page.wait_for_timeout(200)
            assert "sin datos todavía" in page.inner_text("#v-workspace")
            page.click('[data-view="connect"]')
            page.wait_for_timeout(200)
            txt = page.inner_text("#v-connect")
            assert "sin datos todavía" in txt

            # essential vs operator: security section only visible in operator mode
            assert not page.is_visible(".op-only")
            page.click("#modeBtn")
            page.wait_for_timeout(200)
            assert page.is_visible(".op-only")

            # Ctrl+K palette opens, filters and closes with Escape
            page.keyboard.press("Control+k")
            page.wait_for_selector("#palette.open", timeout=5000)
            page.fill("#pinput", "connect")
            page.wait_for_timeout(150)
            assert "Connect" in page.inner_text("#pres")
            page.keyboard.press("Escape")
            assert not page.is_visible("#palette.open")

            # language switch to English
            page.select_option("#lang", "en")
            page.wait_for_timeout(200)
            page.click('[data-view="home"]')
            page.wait_for_timeout(200)
            assert "Home" in page.inner_text("#v-home h1")
            ctx.close()
        finally:
            browser.close()


def test_e2e_network_error_shows_toast(db, hub):
    from playwright.sync_api import sync_playwright

    base, server = hub
    hub_token = mcp_http.create_token("hub-neterr", kind="hub")["token"]
    with sync_playwright() as pw:
        browser = _launch(pw)
        try:
            ctx, page = _page(browser, token=hub_token)
            page.goto(base + "/", wait_until="domcontentloaded")
            page.wait_for_selector("#app", state="visible", timeout=10000)
            # simulate network failure by aborting the API request, then trigger a refresh
            page.route("**/api/hub/overview", lambda route: route.abort())
            page.evaluate("async () => { await load(); }")
            page.wait_for_function(
                "document.querySelector('#toast').style.display === 'block'", timeout=5000
            )
            assert page.inner_text("#toast").strip() != ""
            # the app hides and the login form asks for the token again (no stale data shown)
            page.wait_for_selector("#login", state="visible", timeout=5000)
            ctx.close()
        finally:
            browser.close()


@pytest.fixture
def hub_isolated(db, tmp_path, monkeypatch):
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home2"))
    monkeypatch.delenv("CONCIENCIA_MCP_TOKEN", raising=False)
    import cli as cli_module

    server = hub_server.build_server(cli_module._make_session, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", server
    server.shutdown()
    server.server_close()
