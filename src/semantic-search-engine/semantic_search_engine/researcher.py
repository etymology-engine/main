from __future__ import annotations

import threading
from typing import Dict, List, Optional

from . import etymology as ety
from .database import ProgressCallback, connect, prepare_database
from .english import EnglishResolver, Resolution
from .report import print_report


class EtymologyResearcher:
    """Researches where words come from.

    Finds (and on first use, builds) the etymology database once on
    construction, then can be reused for many lookups. Works offline.

    Any English word can be researched, including forms the dataset does not
    list on their own: inflections (running, geese), spelling variants
    (colour), contractions (they're), derived words (unhappiness) and
    compounds (doghouse) are traced through the words they are made from.
    """

    def __init__(self, on_progress: ProgressCallback = None) -> None:
        # on_progress(rows_loaded) is called while the database is being
        # built for the first time; ignored when it already exists.
        self._db_path = prepare_database(on_progress)
        self._resolver: Optional[EnglishResolver] = None
        self._resolver_lock = threading.Lock()

    # A short-lived connection per call keeps the class safe to share
    # between threads (the Strata web interface uses it that way).
    def _connect(self):
        return connect(self._db_path)

    def _english(self) -> EnglishResolver:
        """The English resolver, loaded on first use (about two seconds)."""
        with self._resolver_lock:
            if self._resolver is None:
                conn = self._connect()
                try:
                    terms = dict(conn.execute("SELECT term, weight FROM english_terms"))
                    affixes = dict(conn.execute("SELECT affix, uses FROM english_affixes"))
                finally:
                    conn.close()
                self._resolver = EnglishResolver(terms, affixes)
            return self._resolver

    def resolve_english(self, word: str) -> Optional[Resolution]:
        """How an English word maps onto dataset headwords, or None."""
        return self._english().resolve(word)

    @staticmethod
    def _english_descendants(conn, word: str) -> List[Dict]:
        out: List[Dict] = []
        for tid, lang in ety.find_references(conn, word).items():
            if lang == "English":
                out += [d for d in ety.descendants(conn, tid) if d not in out]
        return out

    # ------------------------------------------------------------ public API
    def languages(self, word: str) -> List[str]:
        """Return the languages the word can be researched in, sorted by name.

        Includes English whenever the word can be understood as English
        (e.g. "running" via "run"). For a word with no entry of its own
        (usually a reconstructed form such as "*nahts"), returns the
        languages it is cited in as an ancestor.
        """
        word = word.strip()
        conn = self._connect()
        try:
            entries = ety.find_entries(conn, word)
            langs = set(entries.values())
            if "English" not in langs and self.resolve_english(word):
                langs.add("English")
            if "English" not in langs or not langs:
                refs = set(ety.find_references(conn, word).values())
                if "English" in refs:
                    langs.add("English")
                elif not langs:
                    langs = refs
        finally:
            conn.close()
        return sorted(langs)

    def research(self, word: str, language: Optional[str] = None) -> List[Dict]:
        """Return one etymology report per language the word appears in
        (only the given language, if one is passed). An English report, when
        there is one, comes first.

        Each report is a dict with: word, language, ancestry (a tree of
        {relation, lang, term, parents}), source_languages, roots,
        morphology, related, descendants and reference_only. Reports for
        words matched indirectly also have resolution: {kind, note, parts},
        e.g. kind "inflection" with note '"running" is the -ing form of "run"'.
        """
        word = word.strip()
        if not word:
            return []
        wants = (lambda lang: True) if not language else (lambda lang: lang.lower() == language.lower())
        conn = self._connect()
        try:
            entries = {tid: lang for tid, lang in ety.find_entries(conn, word).items() if wants(lang)}
            reports = []

            if wants("English"):
                resolution = self.resolve_english(word)
                if resolution and resolution.kind == "exact":
                    # Make sure the English entry is the one matched, e.g.
                    # "Dog" typed with a capital still finds "dog".
                    if "English" not in entries.values():
                        tid = ety.english_entry_id(conn, resolution.parts[0])
                        if tid:
                            entries[tid] = "English"
                elif resolution:
                    report = ety.build_resolved_report(conn, resolution, word)
                    if report:
                        if not report["descendants"]:
                            # Built from parts, but other words may still cite
                            # this exact word as their source.
                            report["descendants"] = self._english_descendants(conn, word)
                        if resolution.kind in ("derivation", "compound"):
                            # An analysis into parts is a guess; if the word is
                            # very close to a known one, it may be a misspelling.
                            close = self._english().suggest(word, n=3, cutoff=0.85)
                            report["suggestions"] = [s for s in close if s not in resolution.parts]
                        reports.append(report)
                        # A different-case English entry ("Ran" for "ran")
                        # is less likely to be what was meant.
                        entries = {t: l for t, l in entries.items() if l != "English"}

            others = [ety.build_report(conn, tid, lang, word) for tid, lang in entries.items()]
            others.sort(key=lambda r: r["language"] != "English")
            reports += others

            if wants("English") and not any(r["language"] == "English" for r in reports):
                if others:
                    note = (f"There is no English entry for “{word}” in the dataset, "
                            f"so this shows the same spelling in other languages.")
                    for r in others:
                        r.setdefault("resolution", {"kind": "other-language", "note": note, "parts": []})
                # No etymology entry, but other words name it as their
                # English source (e.g. "previous"): show what came from it.
                for tid, lang in ety.find_references(conn, word).items():
                    if lang == "English":
                        ref = ety.build_reference_report(conn, tid, lang, word)
                        if ref:
                            ref["resolution"] = {
                                "kind": "reference", "parts": [],
                                "note": (f"The dataset has no etymology entry for “{word}” itself, "
                                         f"but it records words that came from it."),
                            }
                            reports.insert(0, ref)
                            break

            if not reports:
                # Not an entry of its own: maybe a reconstructed ancestor.
                refs = [ety.build_reference_report(conn, tid, lang, word)
                        for tid, lang in ety.find_references(conn, word).items() if wants(lang)]
                reports = sorted((r for r in refs if r), key=lambda r: r["language"] != "English")
            return reports
        finally:
            conn.close()

    def lineage(self, word: str, language: Optional[str] = None) -> List[str]:
        """Return the chain of languages the word came through, most recent
        first, e.g. ["English", "Middle English", "Old English", ...].

        Uses English if possible and no language is given, otherwise the
        language with the deepest recorded history. Empty if not found.
        """
        reports = self.research(word, language)
        if not reports:
            return []
        report = best_report(reports)
        return [report["language"], *report["source_languages"]]

    def suggest(self, word: str, n: int = 6) -> List[str]:
        """English words spelled similarly, for when a word is not found."""
        return self._english().suggest(word, n)


def best_report(reports: List[Dict]) -> Dict:
    """The English report if there is one; otherwise the history that most
    languages with this spelling agree on. An English report that only lists
    what came from the word gives way to that (e.g. "sushi": most languages
    borrowed it from Japanese, outvoting Papiamentu "sushi", "dirty")."""
    english = next((r for r in reports if r["language"] == "English"), None)
    if english and not english.get("reference_only"):
        return english

    def source(r):
        a = r["ancestry"]
        return (a[0]["lang"], a[0]["term"]) if a else None

    votes: Dict = {}
    for r in reports:
        if source(r):
            votes[source(r)] = votes.get(source(r), 0) + 1
    if not votes:
        return english or reports[0]
    top = max(votes, key=votes.get)
    agreeing = [r for r in reports if source(r) == top]
    return max(agreeing, key=lambda r: ety.tree_depth(r["ancestry"]))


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
        suggestions = researcher.suggest(word)
        if suggestions:
            print("Did you mean: " + ", ".join(suggestions) + "?")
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
        return
    best = best_report(reports)
    for report in [best] + [r for r in reports if r is not best]:
        print_report(report)
