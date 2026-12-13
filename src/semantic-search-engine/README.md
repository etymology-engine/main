# semantic-search-engine

An etymology research tool. Give it a word and it reports where the word comes from:

- which language(s) the word exists in
- its full ancestry, e.g. *night* ← Middle English *nighte* ← Old English *niht* ← Proto-Germanic *\*nahts* ← Proto-Indo-European *\*nókʷts*, and whether each step was inherited, borrowed, a calque, etc.
- the chain of languages it passed through
- reconstructed roots (e.g. Proto-Indo-European)
- how it was built: prefixes, suffixes, compound parts, blends, clippings
- related words: cognates, doublets, older spellings
- words in other languages that descend from it

It works fully offline, using the Wiktionary-derived [etymology-db](https://github.com/droher/etymology-db) dataset,
and is structured as an importable Python package.

## Any English word

The dataset only has entries for dictionary headwords ("run", not "running"). Any other English word is traced through
the headwords it comes from, and the report explains how (its `resolution` note):

| Kind | Example |
|---|---|
| Inflections, including irregular ones | running → run, geese → goose, brought → bring, happier → happy |
| British/American spelling | colour → color, realised → realize |
| Punctuation, accents, spacing | e-mail → email, naïve → naive, rock'n'roll → rock and roll |
| Contractions | they're → they + are, o'clock → of the clock |
| Prefixes and suffixes | overthinking → overthink, rewritten → re- + write |
| Compounds | readline → read + line |
| Words with no entry of their own | previous: shows the words that came from it (previously, previousness) |
| Same spelling in other languages | sushi: the history most languages agree on (borrowed from Japanese 寿司) |
| Misspellings | recieve → "Did you mean: receive?" |

Analyses into parts are inferred, not recorded in the dataset, and are worded that way ("looks like it is built from").

## Setup

Put `etymology.csv` (or the gzipped `etymology.csv.gz` download) in the `data/` folder. That's all: the file is never
modified. The first time the package is used it builds an indexed database (`data/etymology.db`, ~830 MB) from the CSV,
which takes about 30 seconds; every lookup after that is instant. If the CSV is replaced with a newer one, the database
is rebuilt automatically.

## Usage as a module

```python
from semantic_search_engine import EtymologyResearcher, print_report

researcher = EtymologyResearcher()

# Languages the word appears in
researcher.languages("night")
# -> ["English", "Italian", "Portuguese"]

# Close English words, for misspellings
researcher.suggest("recieve")
# -> ["receive", "relieve", ...]

# Chain of languages the word came through
researcher.lineage("night")
# -> ["English", "Middle English", "Old English", "Proto-West Germanic",
#     "Proto-Germanic", "Proto-Indo-European"]

# Full reports, one per language (or pass language="English")
reports = researcher.research("night", language="English")
print_report(reports[0])
```

Each report is a dict with the keys `word`, `language`, `ancestry` (a tree of `{relation, lang, term, parents}`),
`source_languages`, `roots`, `morphology`, `related`, `descendants` and `reference_only` (`True` for reconstructed forms
such as `*nahts`, which are known only as the ancestor of other words).

To prompt the user for a word instead:

```python
from semantic_search_engine import prompt_and_research

prompt_and_research()
```

## Usage as a CLI

Run from this folder:

```bash
python -m semantic_search_engine "night"
python -m semantic_search_engine "night" --lang English
python -m semantic_search_engine            # prompts for a word
```

Prints the report:

```
======================================================================
  night  —  English
======================================================================

Ancestry (most recent → oldest):
    └─ inherited from nighte [Middle English]
        └─ inherited from niht [Old English]
            └─ inherited from *naht [Proto-West Germanic]
                └─ inherited from *nahts [Proto-Germanic]
                    └─ inherited from *nókʷts [Proto-Indo-European]
...
```

## Usage as an app (Strata)

Double-click `Start Strata.bat`, or run:

```bash
python -m semantic_search_engine.app
```

This opens a visual interface in your web browser. It runs only on your own computer, with no internet needed. Close
the window to stop it.

## Requirements

- Python 3.9+ (standard library only, no packages to install)
