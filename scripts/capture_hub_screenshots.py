"""Update 4.1: capture Workspace Hub screenshots (Edge headless via Playwright) with seeded local data.

Runs against an in-process hub_server with an isolated CONCIENCIA_HOME so nothing touches the user's data.
Output: docs/product/screenshots/*.png
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
OUT = REPO / "docs" / "product" / "screenshots"
EDGE = os.path.expandvars(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def _run(home: Path, args: list[str], timeout: int = 300):
    env = dict(os.environ)
    env.update({"CONCIENCIA_HOME": str(home), "PYTHONUTF8": "1"})
    for k in ("DATABASE_URL", "CONCIENCIA_MCP_TOKEN"):
        env.pop(k, None)
    return subprocess.run([sys.executable, str(BACKEND / "cli.py"), *args], cwd=str(BACKEND),
                          env=env, capture_output=True, text=True, timeout=timeout,
                          encoding="utf-8", errors="replace")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="conciencia-hub-shots-"))
    home = base / "home"
    proj = base / "demo-project"
    proj.mkdir(parents=True)
    (proj / "README.md").write_text("# Demo project\n", encoding="utf-8")
    (proj / "app.py").write_text("print('hola')\n", encoding="utf-8")
    os.environ["CONCIENCIA_HOME"] = str(home)
    os.environ.pop("DATABASE_URL", None)
    os.environ.pop("CONCIENCIA_MCP_TOKEN", None)

    for args in (["setup", "--local"], ["workspace", "add", str(proj)], ["workspace", "scan"],
                 ["workspace", "audit", "--json"], ["connect", "devices", "--name", "Notebook Owner"]):
        res = _run(home, args)
        if res.returncode != 0:
            print("FAILED:", args, res.stdout[-800:], res.stderr[-800:])
            return 1

    # local hub server with a dedicated token
    sys.path.insert(0, str(BACKEND))
    from app.services import hub_server, mcp_http  # noqa: E402

    token = mcp_http.create_token("screenshots", None)["token"]
    from app import database  # noqa: E402
    from app.paths import local_database_url  # noqa: E402
    from sqlalchemy import create_engine  # noqa: E402
    from sqlalchemy.orm import sessionmaker  # noqa: E402

    engine = create_engine(local_database_url(home), connect_args={"check_same_thread": False})
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    server = hub_server.build_server(lambda: Session(), host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"

    from playwright.sync_api import sync_playwright

    shots: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=EDGE, headless=True)
        ctx = browser.new_context(viewport={"width": 1360, "height": 900}, device_scale_factor=1)
        page = ctx.new_page()
        page.add_init_script(f"localStorage.setItem('hub_token', {json.dumps(token)});")
        page.goto(base_url + "/", wait_until="networkidle")
        page.wait_for_selector("#app", state="visible", timeout=15000)

        def snap(name: str):
            path = OUT / name
            page.screenshot(path=str(path), full_page=False)
            shots.append(str(path))

        snap("01-home-essential-dark.png")
        page.click("#modeBtn")  # Operator mode
        page.wait_for_timeout(300)
        snap("02-home-operator-dark.png")
        for view, name in (("workspace", "03-workspace-dark.png"), ("context", "04-context-dark.png"),
                           ("intelligence", "05-intelligence-dark.png"), ("mission", "06-mission-control-dark.png"),
                           ("connect", "07-connect-dark.png")):
            page.click(f'[data-view="{view}"]')
            page.wait_for_timeout(250)
            snap(name)
        # Ctrl+K palette
        page.keyboard.press("Control+k")
        page.wait_for_timeout(250)
        snap("08-command-palette.png")
        page.keyboard.press("Escape")
        # light theme + Spanish already default; switch theme
        page.click("#themeBtn")
        page.click('[data-view="home"]')
        page.wait_for_timeout(250)
        snap("09-home-light.png")
        page.click("#themeBtn")
        # English
        page.select_option("#lang", "en")
        page.click('[data-view="mission"]')
        page.wait_for_timeout(250)
        snap("10-mission-control-en.png")
        # mobile
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        mpage = mctx.new_page()
        mpage.add_init_script(f"localStorage.setItem('hub_token', {json.dumps(token)});")
        mpage.goto(base_url + "/", wait_until="networkidle")
        mpage.wait_for_selector("#app", state="visible", timeout=15000)
        mpage.wait_for_timeout(400)
        mpage.screenshot(path=str(OUT / "11-home-mobile.png"))
        shots.append(str(OUT / "11-home-mobile.png"))
        browser.close()

    server.shutdown()
    server.server_close()
    print(json.dumps({"shots": shots, "bytes": {Path(s).name: Path(s).stat().st_size for s in shots}}, indent=1))
    shutil.rmtree(base, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
