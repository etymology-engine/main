"""Etymology engine: combines the lang16-detector and semantic-search-engine
modules, then asks an LLM (via an OpenAI-compatible API) to decide what
language a text is in and where the word originates from.

Configuration is read from a .env file in the current working directory
(or the project root):

    OPENAI_BASE_URL=https://api.openai.com/v1
    OPENAI_API_KEY=sk-...
    OPENAI_MODEL=gpt-4o-mini

Usage:
    from etymology_engine import analyze

    result = analyze("bonjour")
    print(result["llm_verdict"])
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
from openai import OpenAI

# --------------------------------------------------------------------------
# Module imports. The two modules live in sibling folders under src/, so we
# add them to sys.path so they can be imported regardless of the caller's
# working directory.
# --------------------------------------------------------------------------

import sys

_SRC_DIR = Path(__file__).resolve().parent
for _module_dir in (_SRC_DIR / "lang16-detector", _SRC_DIR / "semantic-search-engine"):
    if str(_module_dir) not in sys.path:
        sys.path.insert(0, str(_module_dir))

from lang16_detector import LanguageDetector  # noqa: E402
from semantic_search_engine import EtymologyResearcher  # noqa: E402

# --------------------------------------------------------------------------
# Language code mapping: the detector returns ISO 639-1 codes, while the
# etymology database uses full language names.
# --------------------------------------------------------------------------

# all 16 languages that our Etymology engine can recognize

ISO_TO_LANG_NAME = {
    "ca": "Catalan",
    "da": "Danish",
    "de": "German",
    "el": "Greek",
    "en": "English",
    "eo": "Esperanto",
    "es": "Spanish",
    "fi": "Finnish",
    "fr": "French",
    "hu": "Hungarian",
    "it": "Italian",
    "la": "Latin",
    "nl": "Dutch",
    "pt": "Portuguese",
    "sv": "Swedish",
    "zh": "Chinese",
}

LANG_NAME_TO_ISO = {name: code for code, name in ISO_TO_LANG_NAME.items()}

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

# Load .env from the current working directory, then the project root.
load_dotenv()
load_dotenv(Path(__file__).resolve().parent / ".env")

OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

_SYSTEM_PROMPT = """You are a linguistics expert. You are given:
1. The input text.
2. A language-detection probability distribution from a neural model.
3. An etymology report from a database (ancestry, source languages, roots).

Decide what language the text is in and where the word originates from.
Return your answer as JSON with exactly these keys:
{
  "language": "the detected language name",
  "confidence": 0.0-1.0,
  "origin": "a short explanation of where the word originates from",
  "source_languages": ["languages it came through, most recent first"],
  "reasoning": "a brief explanation of how you reached this conclusion"
}
Do not include any text outside the JSON object."""


# --------------------------------------------------------------------------
# The engine
# --------------------------------------------------------------------------

class EtymologyEngine:
    """Runs the detector, the etymology researcher, and the LLM."""

    def __init__(self, on_progress=None) -> None:
        """Create the engine.

        on_progress(rows_loaded) is called while the etymology database is
        being built for the first time (see EtymologyResearcher).
        """
        self._detector = LanguageDetector()
        self._researcher = EtymologyResearcher(on_progress=on_progress)
        self._client = OpenAI(
            base_url=OPENAI_BASE_URL,
            api_key=OPENAI_API_KEY,
        )

    # -- Step 1: language detection --------------------------------------

    def detect(self, text: str) -> Dict[str, float]:
        """Return the detector's probability distribution over languages."""
        return self._detector.detect(text)

    def predict(self, text: str) -> str:
        """Return the detector's top language code (ISO 639-1)."""
        return self._detector.predict(text)

    # -- Step 2: etymology research --------------------------------------

    def research(self, word: str, language_name: Optional[str] = None) -> List[Dict]:
        """Return etymology reports for the word.

        If language_name is given, only that language's report is returned.
        Otherwise all languages the word appears in are returned.
        """
        return self._researcher.research(word, language_name)

    def lineage(self, word: str, language_name: Optional[str] = None) -> List[str]:
        """Return the chain of languages the word came through."""
        return self._researcher.lineage(word, language_name)

    # -- Step 3: LLM verdict ---------------------------------------------

    def ask_llm(
        self,
        text: str,
        distribution: Dict[str, float],
        etymology_reports: List[Dict],
    ) -> Dict[str, Any]:
        """Ask the LLM to decide the language and origin of the text."""
        # Build a compact summary of the etymology reports for the prompt.
        report_summary = []
        for report in etymology_reports:
            summary = {
                "word": report["word"],
                "language": report["language"],
                "source_languages": report["source_languages"],
                "roots": [f"{term} ({lang})" for lang, term in report["roots"]],
                "ancestry": _flatten_ancestry(report["ancestry"]),
            }
            report_summary.append(summary)

        user_prompt = json.dumps(
            {
                "input_text": text,
                "language_detection_distribution": distribution,
                "etymology_reports": report_summary,
            },
            ensure_ascii=False,
            indent=2,
        )

        response = self._client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
        )

        content = response.choices[0].message.content or ""
        return _parse_llm_json(content)

    # -- Full pipeline ----------------------------------------------------

    def analyze(self, text: str) -> Dict[str, Any]:
        """Run the full pipeline and return a combined result.

        Returns a dict with:
            input_text, detection (distribution + top language),
            etymology (reports), llm_verdict (the LLM's JSON answer).
        """
        text = text.strip()
        if not text:
            raise ValueError("Input text must not be empty.")

        # Step 1: detect the language.
        distribution = self.detect(text)
        top_code = max(distribution, key=lambda c: distribution[c])
        top_lang_name = ISO_TO_LANG_NAME.get(top_code, top_code)

        # Step 2: research the etymology. Try the top detected language
        # first; if the word isn't found there, fall back to any language.
        word = text.split()[0].strip(".,!?;:\"'()[]{}") if text.split() else text
        reports = self.research(word, top_lang_name)
        if not reports:
            reports = self.research(word)

        # Step 3: ask the LLM, the LLM takes the text and the distribution and compares it with the reports to generate a verdict.
        verdict = self.ask_llm(text, distribution, reports)

        return {
            "input_text": text,
            "detection": {
                "distribution": distribution,
                "top_language_code": top_code,
                "top_language": top_lang_name,
            },
            "etymology": reports,
            "llm_verdict": verdict,
        }


# --------------------------------------------------------------------------
# Helpers, all the helper functions used below
# --------------------------------------------------------------------------

def _flatten_ancestry(nodes: List[Dict], depth: int = 0) -> List[str]:
    """Flatten the ancestry tree into a list of readable strings."""
    out = []
    for node in nodes:
        out.append(f"{'  ' * depth}{node['relation']} {node['term']} [{node['lang']}]")
        out.extend(_flatten_ancestry(node["parents"], depth + 1))
    return out


def _parse_llm_json(content: str) -> Dict[str, Any]:
    """Extract a JSON object from the LLM's response, tolerating stray text."""
    # Try to find the first { ... } block.
    start = content.find("{")
    end = content.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(content[start : end + 1])
        except json.JSONDecodeError:
            pass
    # Fall back to returning the raw text.
    return {"raw": content}


# --------------------------------------------------------------------------
# Convenience function
# --------------------------------------------------------------------------

_engine: Optional[EtymologyEngine] = None


def analyze(text: str) -> Dict[str, Any]:
    """Analyze a text: detect its language, research its etymology, and ask
    an LLM to decide the language and origin.

    The engine is created lazily on first call and reused afterwards.
    """
    global _engine
    if _engine is None:
        _engine = EtymologyEngine()
    return _engine.analyze(text)


if __name__ == "__main__":
    import sys as _sys

    if len(_sys.argv) < 2:
        print("Usage: python etymology_engine.py <text>")
        _sys.exit(1)
    result = analyze(" ".join(_sys.argv[1:]))
    print(json.dumps(result, ensure_ascii=False, indent=2))