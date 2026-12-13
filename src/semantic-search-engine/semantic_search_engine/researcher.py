from __future__ import annotations

from typing import Dict, List, Optional

from . import etymology as ety
from .database import ProgressCallback, connect, prepare_database
from .report import print_report


class EtymologyResearcher:
    """Researches where words come from.

    Finds (and on first use, builds) the etymology database once on
    construction, then can be reused for many lookups. Works offline.
    """

    def __init__(self, on_progress: ProgressCallback = None) -> None:
        # on_progress(rows_loaded) is called while the database is being
        # built for the first time; ignored when it already exists.
        self._db_path = prepare_database(on_progress)

    # A short-lived connection per call keeps the class safe to share
    # between threads (the Strata web interface uses it that way).
    def _connect(self):
        return connect(self._db_path)

    def languages(self, word: str) -> List[str]:
        """Return the languages the word appears in, sorted by name.

        For a word with no entry of its own (usually a reconstructed form
        such as "*nahts"), returns the languages it is cited in as an ancestor.
        """
        word = word.strip()
        conn = self._connect()
        try:
            entries = ety.find_entries(conn, word) or ety.find_references(conn, word)
        finally:
            conn.close()
        return sorted(set(entries.values()))

    def research(self, word: str, language: Optional[str] = None) -> List[Dict]:
        """Return one etymology report per language the word appears in
        (only the given language, if one is passed).

        Each report is a dict with: word, language, ancestry (a tree of
        {relation, lang, term, parents}), source_languages, roots,
        morphology, related, descendants and reference_only.
        """
        word = word.strip()
        conn = self._connect()
        try:
            def matching(entries: Dict[str, str]) -> Dict[str, str]:
                if not language:
                    return entries
                return {k: v for k, v in entries.items() if v.lower() == language.lower()}

            entries = ety.find_entries(conn, word)
            if entries:
                return [ety.build_report(conn, tid, lang, word)
                        for tid, lang in matching(entries).items()]

            # Not an entry of its own: maybe a reconstructed ancestor.
            reports = [ety.build_reference_report(conn, tid, lang, word)
                       for tid, lang in matching(ety.find_references(conn, word)).items()]
            return [r for r in reports if r]
        finally:
            conn.close()

    def lineage(self, word: str, language: Optional[str] = None) -> List[str]:
        """Return the chain of languages the word came through, most recent
        first, e.g. ["English", "Middle English", "Old English", ...].

        Uses English if the word exists in it and no language is given,
        otherwise the first language alphabetically. Empty if not found.
        """
        reports = self.research(word, language)
        if not reports:
            return []
        report = next((r for r in reports if r["language"] == "English"), reports[0])
        return [report["language"], *report["source_languages"]]


def prompt_and_research(researcher: Optional[EtymologyResearcher] = None) -> None:
    """Prompt the user for a word and print a full etymology report."""
    word = input("Enter a word to research: ").strip()
    if not word:
        print("No word entered.")
        return

    try:
        researcher = researcher or EtymologyResearcher()
    except FileNotFoundError as e:
        print(e)
        return

    languages = researcher.languages(word)
    if not languages:
        print(f"No etymology data found for '{word}'.")
        return
    print(f"\n'{word}' appears in {len(languages)} language(s): {', '.join(languages)}\n")

    language = None
    if len(languages) > 1:
        language = input(
            "Which language? (Enter for all, or type a name, e.g. English): "
        ).strip() or None

    reports = researcher.research(word, language)
    if not reports:
        print(f"No entry for '{word}' in {language}.")
    for report in reports:
        print_report(report)
