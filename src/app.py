"""Flask web UI for the etymology engine.

Run (from the src folder):
    python app.py

or with Docker:
    docker compose up --build

The page shows database build progress on first launch, then lets you
analyze a word: it detects the language, researches the etymology, and
asks an LLM for a verdict.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Optional

from flask import Flask, jsonify, render_template, request

# Make the etymology engine importable regardless of the working directory.
_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from etymology_engine import EtymologyEngine  # noqa: E402

_APPROX_TOTAL_ROWS = 4_222_599  # size of the 2023 dataset; for the progress bar

app = Flask(__name__)

# --------------------------------------------------------------------------
# The engine is created in the background, because on first launch it builds
# the etymology database; the page shows progress meanwhile.
# --------------------------------------------------------------------------

_state = {"status": "starting", "rows": 0, "message": ""}
_state_lock = threading.Lock()
_engine: Optional[EtymologyEngine] = None


def _prepare() -> None:
    global _engine

    def progress(rows: int) -> None:
        with _state_lock:
            _state.update(status="building", rows=rows)
            

    try:
        _engine = EtymologyEngine(on_progress=progress)
        with _state_lock:
            _state.update(status="ready")
    except FileNotFoundError as e:
        with _state_lock:
            _state.update(status="missing", message=str(e))
    except Exception as e:  # show any other problem in the page
        with _state_lock:
            _state.update(status="error", message=f"{type(e).__name__}: {e}")

# this is a function :)
def _status() -> dict:
    with _state_lock:
        s = dict(_state)
    if s["status"] == "building":
        s["percent"] = min(99, round(100 * s["rows"] / _APPROX_TOTAL_ROWS))
    return s


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    return jsonify(_status())


@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    if _status()["status"] != "ready":
        return jsonify({"error": "Database is not ready yet."}), 503

    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "No text given."}), 400

    try:
        result = _engine.analyze(text)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": f"{type(e).__name__}: {e}"}), 500


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    threading.Thread(target=_prepare, daemon=True).start()

    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)


if __name__ == "__main__":
    main()