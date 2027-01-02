"""Tiny local server that streams REAL `conciencia` CLI runs into a terminal UI.

- GET  /            -> terminal player (terminal/index.html)
- POST /run {args}  -> spawns backend/.venv/Scripts/conciencia.exe against the
                       isolated demo DB and streams stdout/stderr back as text.

Only binds 127.0.0.1. Used to capture terminal screenshots and the CLI demo
video with verbatim command output (nothing is faked or edited).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BACKEND = os.path.join(ROOT, "backend")
EXE = os.path.join(BACKEND, ".venv", "Scripts", "conciencia.exe")
STATIC = os.path.join(HERE, "terminal")
PORT = int(os.environ.get("TERMINAL_PORT", "8766"))


def base_env(cols: int) -> dict:
    env = dict(os.environ)
    env["DATABASE_URL"] = "sqlite:///./demo-ai-lounge.db"
    env["COLUMNS"] = str(cols)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["TERM"] = "dumb"
    env.pop("NO_COLOR", None)
    env.pop("FORCE_COLOR", None)
    return env


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):  # quiet
        pass

    def _static(self, rel: str, ctype: str):
        path = os.path.join(STATIC, rel)
        if not os.path.exists(path):
            self.send_error(404)
            return
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/terminal.css"):
            return self._static("terminal.css", "text/css; charset=utf-8")
        if self.path.startswith("/terminal.js"):
            return self._static("terminal.js", "application/javascript; charset=utf-8")
        return self._static("index.html", "text/html; charset=utf-8")

    def do_POST(self):
        if not self.path.startswith("/run"):
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        args = [str(a) for a in body.get("args", [])]
        cols = int(body.get("cols", 118))
        cmd = [EXE] + args
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            p = subprocess.Popen(cmd, cwd=BACKEND, env=base_env(cols),
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 bufsize=0)
            fd = p.stdout.fileno()
            while True:
                chunk = os.read(fd, 4096)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
            p.wait()
        except Exception as exc:  # noqa: BLE001
            self.wfile.write(f"\n[terminal error] {exc}\n".encode())
            self.wfile.flush()


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"terminal server on http://127.0.0.1:{PORT}", flush=True)
    srv.serve_forever()
