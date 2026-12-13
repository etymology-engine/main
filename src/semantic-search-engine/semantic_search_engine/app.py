"""Strata: a visual interface for EtymologyResearcher.

Run (from the semantic-search-engine folder):
    python -m semantic_search_engine.app

or double-click "Start Strata.bat". This starts a small server on your own
computer (127.0.0.1 only: nothing is exposed to the network and no internet
is used) and opens the interface in your web browser. Close the window, or
press Ctrl+C, to stop it.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

from .researcher import EtymologyResearcher, best_report

_UI_FILE = Path(os.path.dirname(os.path.abspath(__file__))) / "ui" / "index.html"
_PREFERRED_PORTS = (8765, 8766, 8767, 0)  # 0 = any free port
_APPROX_TOTAL_ROWS = 4_222_599            # size of the 2023 dataset; for the progress bar

# --------------------------------------------------------------------------
# The researcher is created in the background, because on first launch it
# builds the database; the page shows progress meanwhile.
# --------------------------------------------------------------------------

_state = {"status": "starting", "rows": 0, "message": ""}
_state_lock = threading.Lock()
_researcher: Optional[EtymologyResearcher] = None


def _prepare() -> None:
    global _researcher

    def progress(rows: int) -> None:
        with _state_lock:
            _state.update(status="building", rows=rows)

    try:
        _researcher = EtymologyResearcher(on_progress=progress)
        with _state_lock:
            _state.update(status="ready")
    except FileNotFoundError as e:
        with _state_lock:
            _state.update(status="missing", message=str(e))
    except Exception as e:  # show any other problem in the page
        with _state_lock:
            _state.update(status="error", message=f"{type(e).__name__}: {e}")


def _status() -> dict:
    with _state_lock:
        s = dict(_state)
    if s["status"] == "building":
        s["percent"] = min(99, round(100 * s["rows"] / _APPROX_TOTAL_ROWS))
    return s


def _lookup(word: str, language: Optional[str]) -> dict:
    languages = _researcher.languages(word)
    if not languages:
        return {"word": word, "languages": [], "report": None,
                "suggestions": _researcher.suggest(word)}
    if language in languages:
        reports = _researcher.research(word, language)
    else:
        # No language chosen: English if possible, otherwise the language
        # where the word has the deepest recorded history.
        reports = _researcher.research(word)
    report = best_report(reports) if reports else None
    return {"word": word, "languages": languages,
            "language": report["language"] if report else language,
            "report": report,
            "suggestions": [] if report else _researcher.suggest(word)}


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the console quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: dict, code: int = 200) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def do_GET(self):
        url = urlparse(self.path)
        params = {k: v[0] for k, v in parse_qs(url.query).items()}

        if url.path in ("/", "/index.html"):
            self._send(200, _UI_FILE.read_bytes(), "text/html; charset=utf-8")
        elif url.path == "/api/status":
            self._json(_status())
        elif url.path == "/api/lookup":
            if _status()["status"] != "ready":
                self._json({"error": "Database is not ready yet."}, 503)
                return
            word = params.get("word", "").strip()
            if not word:
                self._json({"error": "No word given."}, 400)
                return
            try:
                self._json(_lookup(word, params.get("lang")))
            except Exception as e:
                self._json({"error": f"{type(e).__name__}: {e}"}, 500)
        else:
            self._send(404, b"Not found", "text/plain")


class _Server(ThreadingHTTPServer):
    # On Windows, address reuse lets a second process bind a port that is
    # already in use, so two copies of Strata would silently share one port.
    # Without it, a second copy moves on to the next free port instead.
    allow_reuse_address = False
    daemon_threads = True


def _start_server() -> ThreadingHTTPServer:
    for port in _PREFERRED_PORTS:
        try:
            return _Server(("127.0.0.1", port), _Handler)
        except OSError:
            continue
    raise RuntimeError("Could not open a local port.")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    threading.Thread(target=_prepare, daemon=True).start()

    server = _start_server()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Strata is running at {url}")
    print("Close this window or press Ctrl+C to stop.", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
