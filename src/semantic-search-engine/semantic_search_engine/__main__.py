import sys

from .report import print_report
from .researcher import EtymologyResearcher, best_report, prompt_and_research


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    # No word given: ask for one interactively.
    if len(sys.argv) < 2:
        prompt_and_research()
        return

    args = sys.argv[1:]
    language = None
    if "--lang" in args:
        i = args.index("--lang")
        if i + 1 >= len(args):
            print('Usage: python -m semantic_search_engine "<word>" [--lang <language>]')
            sys.exit(1)
        language = args[i + 1]
        del args[i:i + 2]
    word = " ".join(args)

    try:
        researcher = EtymologyResearcher()
    except FileNotFoundError as e:
        print(e)
        sys.exit(1)

    reports = researcher.research(word, language)
    if not reports:
        where = f" in {language}" if language else ""
        print(f"No etymology data found for '{word}'{where}.")
        suggestions = researcher.suggest(word)
        if suggestions:
            print("Did you mean: " + ", ".join(suggestions) + "?")
        sys.exit(1)
    best = best_report(reports)
    for report in [best] + [r for r in reports if r is not best]:
        print_report(report)


if __name__ == "__main__":
    main()
