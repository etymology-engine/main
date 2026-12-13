"""Etymology queries: tracing ancestry, roots, word formation and descendants.

Every function takes an open sqlite3 connection from database.connect().
Relation types follow the etymology-db schema (see data/readme.md).
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict

# Relations that point from a word to an ancestor/source word.
ANCESTRY_RELS = {
    "inherited_from": "inherited from",
    "borrowed_from": "borrowed from",
    "learned_borrowing_from": "learned borrowing from",
    "semi_learned_borrowing_from": "semi-learned borrowing from",
    "orthographic_borrowing_from": "orthographic borrowing from",
    "unadapted_borrowing_from": "unadapted borrowing from",
    "derived_from": "derived from",
    "calque_of": "calque of",
    "semantic_loan_of": "semantic loan of",
    "phono-semantic_matching_of": "phono-semantic matching of",
    "back-formation_from": "back-formation from",
}

ROOT_RELS = {"root", "has_root"}

MORPHOLOGY_RELS = {
    "has_prefix": "prefix",
    "has_prefix_with_root": "base (with prefix)",
    "has_suffix": "suffix",
    "has_suffix_with_root": "base (with suffix)",
    "has_confix": "confix part",
    "has_affix": "affix/part",
    "compound_of": "compound part",
    "blend_of": "blend of",
    "clipping_of": "clipping of",
    "abbreviation_of": "abbreviation of",
    "initialism_of": "initialism of",
    "named_after": "named after",
}

RELATED_RELS = {
    "cognate_of": "cognate",
    "doublet_with": "doublet",
}

MAX_DEPTH = 12          # how far back to follow the ancestry chain
MAX_DESCENDANTS = 25    # descendants listed for an ordinary word
MAX_REF_DESCENDANTS = 200  # descendants listed for an ancestor-only word


# --------------------------------------------------------------------------
# Finding a word
# --------------------------------------------------------------------------

def find_entries(conn: sqlite3.Connection, word: str) -> dict[str, str]:
    """Return {term_id: language} for every language the word has an entry in."""
    rows = conn.execute(
        "SELECT DISTINCT term_id, lang, term FROM etym WHERE term_lc = ?",
        (word.lower(),),
    ).fetchall()
    # Prefer exact-case matches when both exist (e.g. "Polish" vs "polish").
    exact = [r for r in rows if r["term"] == word]
    return {r["term_id"]: r["lang"] for r in (exact or rows)}


def find_references(conn: sqlite3.Connection, word: str) -> dict[str, str]:
    """For words with no entry of their own (typically reconstructed forms such
    as Proto-Germanic *nahts), return {term_id: language} for every place the
    word is cited as the source of another word."""
    variants = list(dict.fromkeys([word, word.lower()]))
    marks = ",".join("?" * len(variants))
    rows = conn.execute(
        f"SELECT DISTINCT related_term_id, related_lang FROM etym "
        f"WHERE related_term IN ({marks}) AND related_term_id IS NOT NULL",
        variants,
    ).fetchall()
    return {r[0]: r[1] for r in rows}


def rows_for(conn: sqlite3.Connection, term_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM etym WHERE term_id = ? ORDER BY rowid", (term_id,)
    ).fetchall()


# --------------------------------------------------------------------------
# Ancestry
# --------------------------------------------------------------------------

def ancestry_chains(rows) -> list[list[sqlite3.Row]]:
    """Direct ancestry of a term as a list of chains.

    Each chain is a list of rows ordered newest -> oldest. Wiktionary's
    "from A, from B, from C" sequences (group_derived_root) become one
    multi-step chain; standalone ancestry relations become single-step chains.
    """
    derived_groups = {
        r["group_tag"] for r in rows
        if r["group_tag"] and r["reltype"] == "group_derived_root"
    }
    # Children of each group, ordered, so a step that is itself a group of
    # alternative forms (group_related_root) can be represented by its first form.
    children: dict[str, list] = defaultdict(list)
    for r in rows:
        if r["parent_tag"]:
            children[r["parent_tag"]].append(r)
    for kids in children.values():
        kids.sort(key=lambda x: x["parent_position"] or 0)

    # A top-level group of alternate forms that contains an ancestry relation
    # and is directly followed by a derivation chain is the chain's first step
    # ("From Middle English nighte, nyght, ..., from Old English niht, ...").
    prepend: dict[str, sqlite3.Row] = {}
    absorbed: set[str] = set()
    top_groups = [r for r in rows if r["group_tag"] and not r["parent_tag"]]
    for g, nxt in zip(top_groups, top_groups[1:]):
        if g["reltype"] == "group_related_root" and nxt["reltype"] == "group_derived_root":
            heads = [k for k in children.get(g["group_tag"], [])
                     if k["reltype"] in ANCESTRY_RELS and k["related_term_id"]]
            if heads:
                prepend[nxt["group_tag"]] = heads[0]
                absorbed.add(g["group_tag"])

    chains: dict[str, list] = defaultdict(list)
    for tag, head in prepend.items():
        chains[tag].append((-1, head))
    singles = []
    for r in rows:
        if r["parent_tag"] in absorbed:
            continue
        if r["parent_tag"] in derived_groups:
            pos = r["parent_position"] or 0
            if r["reltype"] == "group_related_root":
                forms = [k for k in children.get(r["group_tag"], []) if k["related_term_id"]]
                if forms:
                    chains[r["parent_tag"]].append((pos, forms[0]))
            elif r["related_term_id"] and (
                r["reltype"] in ANCESTRY_RELS or r["reltype"] == "etymologically_related_to"
            ):
                chains[r["parent_tag"]].append((pos, r))
        elif r["related_term_id"] and r["reltype"] in ANCESTRY_RELS:
            # Top-level relation, or one listed among alternate forms.
            singles.append([r])

    result = [[row for _, row in sorted(c, key=lambda x: x[0])] for c in chains.values()]
    chained_ids = {r["related_term_id"] for c in result for r in c}
    result += [s for s in singles if s[0]["related_term_id"] not in chained_ids]
    return result


def trace_ancestry(conn: sqlite3.Connection, term_id: str, depth: int = 0, seen=None) -> list[dict]:
    """Recursively follow ancestry links. Returns a tree of nodes:
    {"relation", "lang", "term", "parents": [...]}."""
    seen = seen if seen is not None else set()
    if depth >= MAX_DEPTH or term_id in seen:
        return []
    seen.add(term_id)

    nodes = []
    for chain in ancestry_chains(rows_for(conn, term_id)):
        # Keep only chain steps not already explored elsewhere in the tree.
        steps = []
        for r in chain:
            if r["related_term_id"] in seen:
                break
            steps.append(r)
        if not steps:
            continue
        for r in steps:
            seen.add(r["related_term_id"])
        # Only the oldest step needs further tracing; earlier steps are
        # already explained by the chain itself.
        last = steps[-1]
        seen.discard(last["related_term_id"])
        parents = trace_ancestry(conn, last["related_term_id"], depth + 1, seen)

        # Build the chain bottom-up as nested nodes.
        for r in reversed(steps):
            parents = [{
                "relation": ANCESTRY_RELS.get(r["reltype"], "from"),
                "lang": r["related_lang"],
                "term": r["related_term"],
                "parents": parents,
            }]
        nodes.extend(parents)
    return nodes


def descendants(conn: sqlite3.Connection, term_id: str, limit: int = MAX_DESCENDANTS) -> list[dict]:
    placeholders = ",".join("?" * len(ANCESTRY_RELS))
    rows = conn.execute(
        f"""SELECT DISTINCT lang, term, reltype FROM etym
            WHERE related_term_id = ? AND reltype IN ({placeholders})
            ORDER BY lang, term LIMIT ?""",
        (term_id, *ANCESTRY_RELS, limit),
    ).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------
# Reports
# --------------------------------------------------------------------------

def build_report(conn: sqlite3.Connection, term_id: str, lang: str, word: str) -> dict:
    """Full etymology report for one entry (a word in one language)."""
    rows = rows_for(conn, term_id)
    tree = trace_ancestry(conn, term_id)

    groups = {r["group_tag"]: r["reltype"] for r in rows if r["group_tag"]}
    roots, morphology, related = [], defaultdict(list), defaultdict(list)
    for r in rows:
        rel, label = r["reltype"], (r["related_lang"], r["related_term"])
        if not r["related_term"]:
            continue
        parent_group = groups.get(r["parent_tag"])
        if parent_group == "group_affix_root":
            morphology["formed from parts"].append(label)
        elif parent_group == "group_related_root":
            related["related forms / cognates"].append(label)
        elif rel in ROOT_RELS:
            roots.append(label)
        elif rel in MORPHOLOGY_RELS:
            morphology[MORPHOLOGY_RELS[rel]].append(label)
        elif rel in RELATED_RELS:
            related[RELATED_RELS[rel]].append(label)
        elif rel == "etymologically_related_to" and not r["parent_tag"]:
            related["related"].append(label)
    if any(r["reltype"] == "is_onomatopoeic" for r in rows):
        morphology.setdefault("onomatopoeic", [])

    # Every language in the ancestry tree, most recent first.
    lineage_langs: list[str] = []

    def walk(nodes):
        for n in nodes:
            if n["lang"] and n["lang"] not in lineage_langs:
                lineage_langs.append(n["lang"])
            walk(n["parents"])
    walk(tree)
    for r_lang, _ in roots:
        if r_lang and r_lang not in lineage_langs:
            lineage_langs.append(r_lang)

    return {
        "word": rows[0]["term"] if rows else word,
        "language": lang,
        "ancestry": tree,
        "source_languages": lineage_langs,
        "roots": list(dict.fromkeys(roots)),
        "morphology": {k: list(dict.fromkeys(v)) for k, v in morphology.items()},
        "related": {k: list(dict.fromkeys(v)) for k, v in related.items()},
        "descendants": descendants(conn, term_id),
        "reference_only": False,
    }


def english_entry_id(conn: sqlite3.Connection, headword: str) -> str | None:
    row = conn.execute(
        "SELECT term_id FROM etym WHERE term_lc = ? AND term = ? AND lang = 'English' LIMIT 1",
        (headword.lower(), headword),
    ).fetchone()
    return row[0] if row else None


_PART_RELATION = {
    "prefix": "prefix", "suffix": "suffix", "base": "base word", "part": "part",
}
_FORM_RELATION = {
    "spelling variant": "spelling variant of",
}


def build_resolved_report(conn: sqlite3.Connection, resolution, query: str) -> dict | None:
    """Report for an English word matched through english.EnglishResolver.

    One headword (inflection, spelling variant): the headword's report, with a
    "form of" layer on top. Several (derivation, compound, contraction): one
    ancestry branch per part.
    """
    info = {"kind": resolution.kind, "note": resolution.note, "parts": resolution.parts}

    if len(resolution.parts) == 1:
        head = resolution.parts[0]
        tid = english_entry_id(conn, head)
        if not tid:
            return None
        report = build_report(conn, tid, "English", head)
        if resolution.kind in ("inflection", "spelling"):
            label = resolution.labels[0] if resolution.labels else ""
            report["ancestry"] = [{
                "relation": _FORM_RELATION.get(label, "form of"),
                "lang": "English", "term": head, "parents": report["ancestry"],
            }]
            report["word"] = query
        if resolution.kind != "exact":
            report["resolution"] = info
        return report

    # Relatives and descendants of the parts are left out on purpose: cousins
    # of "happy" are not cousins of "unhappiness".
    branches, langs, roots = [], [], []
    for part, role in zip(resolution.parts, resolution.labels or ["part"] * len(resolution.parts)):
        tid = english_entry_id(conn, part)
        if not tid:
            continue
        sub = build_report(conn, tid, "English", part)
        branches.append({
            "relation": _PART_RELATION.get(role, "part"),
            "lang": "English", "term": part, "parents": sub["ancestry"],
        })
        langs += [l for l in sub["source_languages"] if l not in langs]
        roots += [r for r in sub["roots"] if r not in roots]
    if not branches:
        return None
    return {
        "word": query,
        "language": "English",
        "ancestry": branches,
        "source_languages": langs,
        "roots": roots,
        "morphology": {"formed from parts": [("English", p) for p in resolution.parts]},
        "related": {},
        "descendants": [],
        "reference_only": False,
        "resolution": info,
    }


def tree_depth(nodes: list) -> int:
    return 1 + max((tree_depth(n["parents"]) for n in nodes), default=0) if nodes else 0


# Relations by which a word is built from another (repackage <- package).
_BUILT_FROM_RELS = (
    "has_prefix_with_root", "has_suffix_with_root", "has_affix", "has_confix",
    "compound_of", "blend_of", "back-formation_from", "clipping_of",
)


def built_from(conn: sqlite3.Connection, term_id: str, limit: int = 60) -> list[dict]:
    """Words that were formed from this one (prefixed, suffixed, compounded)."""
    marks = ",".join("?" * len(_BUILT_FROM_RELS))
    rows = conn.execute(
        f"""SELECT DISTINCT lang, term, reltype FROM etym
            WHERE related_term_id = ? AND reltype IN ({marks}) AND term NOT LIKE '-%' AND term NOT LIKE '%-'
            ORDER BY lang != 'English', lang, term LIMIT ?""",
        (term_id, *_BUILT_FROM_RELS, limit),
    ).fetchall()
    return [{"lang": r["lang"], "term": r["term"], "reltype": "built from it"} for r in rows]


def build_reference_report(conn: sqlite3.Connection, term_id: str, lang: str, word: str) -> dict | None:
    """Report for a word known only through other words: what came from it."""
    desc = descendants(conn, term_id, limit=MAX_REF_DESCENDANTS)
    seen = {(d["lang"], d["term"]) for d in desc}
    desc += [d for d in built_from(conn, term_id) if (d["lang"], d["term"]) not in seen]
    if not desc:
        return None
    return {
        "word": word, "language": lang, "ancestry": [], "source_languages": [],
        "roots": [], "morphology": {}, "related": {},
        "descendants": desc, "reference_only": True,
    }
