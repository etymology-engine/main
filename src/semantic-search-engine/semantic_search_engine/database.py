"""Locating the etymology CSV and turning it into an indexed SQLite database.

The user only has to drop the etymology-db CSV (etymology.csv, or the gzipped
etymology.csv.gz download) into the data/ folder. It is read, never modified,
and an indexed database (etymology.db) is built beside it on first use. If the
CSV is later replaced, the database is rebuilt automatically. No internet
connection is used.
"""

from __future__ import annotations

import csv
import gzip
import io
import os
import sqlite3
from pathlib import Path
from typing import Callable, Optional

# Paths are resolved relative to this package so the module works
# regardless of the caller's working directory.
_PACKAGE_DIR = Path(os.path.dirname(os.path.abspath(__file__)))
_PROJECT_DIR = _PACKAGE_DIR.parent
DATA_DIR = _PROJECT_DIR / "data"
SEARCH_DIRS = (DATA_DIR, _PACKAGE_DIR / "data", _PACKAGE_DIR, _PROJECT_DIR)

_CSV_HEADER_START = "term_id,lang,term,reltype"
_DB_NAME = "etymology.db"

ProgressCallback = Optional[Callable[[int], None]]


def _open_text(path: Path):
    """Open a .csv or .csv.gz file as UTF-8 text (tolerates a BOM)."""
    if path.suffix.lower() == ".gz":
        return io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8-sig", newline="")
    return open(path, encoding="utf-8-sig", newline="")


def _looks_like_etymology_csv(path: Path) -> bool:
    try:
        with _open_text(path) as f:
            return f.readline().strip().lower().startswith(_CSV_HEADER_START)
    except (OSError, UnicodeDecodeError, EOFError, gzip.BadGzipFile):
        return False


def find_csv() -> Path:
    """Locate the etymology CSV without the user configuring anything.

    Prefers etymology.csv / etymology.csv.gz (any capitalization); otherwise
    accepts any CSV whose header matches the etymology-db format.
    """
    preferred = {"etymology.csv", "etymology.csv.gz"}
    candidates: list[Path] = []
    for d in dict.fromkeys(SEARCH_DIRS):
        if d.is_dir():
            candidates += sorted(
                p for p in d.iterdir()
                if p.is_file() and p.name.lower().endswith((".csv", ".csv.gz"))
            )
    candidates.sort(key=lambda p: p.name.lower() not in preferred)  # stable sort
    for path in candidates:
        if _looks_like_etymology_csv(path):
            return path
    raise FileNotFoundError(
        "Could not find the etymology dataset.\n"
        f"Put etymology.csv (or etymology.csv.gz) in:\n    {DATA_DIR}\n"
        "It is available from https://github.com/droher/etymology-db "
        "(see data/explain.txt)."
    )


def _csv_signature(csv_path: Path) -> str:
    st = csv_path.stat()
    return f"{csv_path.name}|{st.st_size}|{int(st.st_mtime)}"


def build_database(csv_path: Path, db_path: Path, on_progress: ProgressCallback = None) -> None:
    """Convert the etymology CSV into an indexed SQLite database.

    on_progress(rows_loaded) is called periodically during the build.
    """
    print(f"Preparing the etymology database from {csv_path.name}.")
    print("This happens once and takes a minute or two...")
    tmp_path = db_path.with_suffix(".db.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    conn = sqlite3.connect(tmp_path)
    conn.execute("PRAGMA journal_mode = OFF")
    conn.execute("PRAGMA synchronous = OFF")
    conn.execute(
        """CREATE TABLE etym (
            term_id TEXT, lang TEXT, term TEXT, term_lc TEXT, reltype TEXT,
            related_term_id TEXT, related_lang TEXT, related_term TEXT,
            position INTEGER, group_tag TEXT, parent_tag TEXT,
            parent_position INTEGER
        )"""
    )

    def none_if_empty(value):
        return value if value not in ("", None) else None

    def to_int(value):
        return int(value) if value not in ("", None) else None

    insert = "INSERT INTO etym VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"
    csv.field_size_limit(10_000_000)
    batch, total = [], 0
    with _open_text(csv_path) as f:
        reader = csv.DictReader(f)
        reader.fieldnames = [h.strip().lower() for h in reader.fieldnames or []]
        for r in reader:
            batch.append((
                r["term_id"], r["lang"], r["term"], r["term"].lower(), r["reltype"],
                none_if_empty(r["related_term_id"]), none_if_empty(r["related_lang"]),
                none_if_empty(r["related_term"]), to_int(r["position"]),
                none_if_empty(r["group_tag"]), none_if_empty(r["parent_tag"]),
                to_int(r["parent_position"]),
            ))
            if len(batch) >= 100_000:
                conn.executemany(insert, batch)
                total += len(batch)
                batch.clear()
                print(f"  {total:,} rows loaded", end="\r")
                if on_progress:
                    on_progress(total)
        if batch:
            conn.executemany(insert, batch)
            total += len(batch)
    conn.commit()
    print(f"  {total:,} rows loaded. Creating indexes...")

    conn.execute("CREATE INDEX idx_term_lc ON etym(term_lc)")
    conn.execute("CREATE INDEX idx_term_id ON etym(term_id)")
    conn.execute("CREATE INDEX idx_related_id ON etym(related_term_id)")
    conn.execute("CREATE INDEX idx_related_term ON etym(related_term)")
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO meta VALUES ('source', ?)", (_csv_signature(csv_path),))
    conn.commit()
    conn.close()
    tmp_path.replace(db_path)
    print("Database ready.\n")


def _db_matches(db_path: Path, csv_path: Path) -> bool:
    """True if db_path was fully built from this exact CSV."""
    if not db_path.exists():
        return False
    try:
        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = 'source'").fetchone()
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        return False
    return bool(row) and row[0] == _csv_signature(csv_path)


def prepare_database(on_progress: ProgressCallback = None) -> Path:
    """Find the CSV, build or rebuild the database if needed, return its path."""
    csv_path = find_csv()
    db_path = csv_path.parent / _DB_NAME
    if not _db_matches(db_path, csv_path):
        build_database(csv_path, db_path, on_progress)
    conn = sqlite3.connect(db_path)
    try:
        # Databases built by earlier versions of this tool lack these.
        conn.execute("CREATE INDEX IF NOT EXISTS idx_related_term ON etym(related_term)")
        cols = [r[1] for r in conn.execute("PRAGMA table_info(english_terms)")]
        if "weight" not in cols:
            # Every English headword, for resolving inflections and the like,
            # with how many etymology rows it has (a rough measure of how
            # well documented, and so how common, the word is).
            conn.execute("DROP TABLE IF EXISTS english_terms")
            conn.execute("CREATE TABLE english_terms AS "
                         "SELECT term, COUNT(*) AS weight FROM etym "
                         "WHERE lang = 'English' GROUP BY term")
            conn.commit()
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'english_affixes'").fetchone():
            # How many English words each English prefix/suffix helps form,
            # so only productive affixes are used to analyse unknown words.
            conn.execute("CREATE TABLE english_affixes AS "
                         "SELECT related_term AS affix, COUNT(DISTINCT term_id) AS uses FROM etym "
                         "WHERE lang = 'English' AND related_lang = 'English' "
                         "AND (related_term LIKE '-%' OR related_term LIKE '%-') "
                         "GROUP BY related_term")
            conn.commit()
    finally:
        conn.close()
    return db_path


def connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn
