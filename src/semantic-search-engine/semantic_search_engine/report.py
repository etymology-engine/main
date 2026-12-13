"""Plain-text formatting of etymology reports."""

from __future__ import annotations

import textwrap
from typing import Dict


def _fmt(label) -> str:
    lang, term = label
    return f"{term} ({lang})" if lang else str(term)


def format_report(report: Dict) -> str:
    """Return a report from EtymologyResearcher.research() as readable text."""
    out = ["=" * 70, f"  {report['word']}  —  {report['language']}", "=" * 70]
    note = (report.get("resolution") or {}).get("note")
    if note:
        out += ["", textwrap.fill(note, width=70, initial_indent="  ", subsequent_indent="  ")]
    if report.get("suggestions"):
        out.append("  Did you mean: " + ", ".join(report["suggestions"]) + "?")

    out.append("\nAncestry (most recent → oldest):")
    if report["ancestry"]:
        def show(nodes, indent=1):
            for n in nodes:
                out.append("    " * indent + f"└─ {n['relation']} {n['term']} [{n['lang']}]")
                show(n["parents"], indent + 1)
        show(report["ancestry"])
    elif report.get("reference_only"):
        out.append("    (known only as the ancestor of the words below)")
    else:
        out.append("    (no recorded ancestry)")

    if report["source_languages"]:
        out.append("\nLanguages in its lineage:")
        out.append("    " + " → ".join([report["language"], *report["source_languages"]]))

    if report["roots"]:
        out.append("\nReconstructed roots:")
        out += [f"    • {_fmt(root)}" for root in report["roots"]]

    if report["morphology"]:
        out.append("\nWord formation:")
        for kind, parts in report["morphology"].items():
            out.append(f"    {kind}: " + ", ".join(_fmt(p) for p in parts) if parts else f"    {kind}")

    if report["related"]:
        out.append("\nRelated words:")
        for kind, words in report["related"].items():
            out.append(f"    {kind}: " + ", ".join(_fmt(w) for w in words[:15]))

    if report["descendants"]:
        out.append("\nWords descended from it:")
        out += [f"    • {d['term']} ({d['lang']}) — {d['reltype'].replace('_', ' ')}"
                for d in report["descendants"]]
    out.append("")
    return "\n".join(out)


def print_report(report: Dict) -> None:
    print(format_report(report))
