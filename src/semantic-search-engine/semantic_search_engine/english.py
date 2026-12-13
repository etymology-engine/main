"""Resolving any English word to entries the etymology dataset has.

The dataset (parsed from Wiktionary) only has etymologies for dictionary
headwords: "run" but not "running", "goose" but not "geese", "color" but not
"colour", "unhappy" but not every word that can be built from it. This module
maps any English word onto those headwords, offline:

  1. normalization   (curly apostrophes, accents, hyphens, "rock 'n' roll")
  2. inflection      (brought -> bring, geese -> goose, studied -> study)
  3. spelling        (colour -> color, realise -> realize)
  4. contraction     (they're -> they + are, o'clock -> of + clock)
  5. derivation      (overthinking -> overthink, unhappiness -> unhappy + -ness)
  6. compound        (sunflowers -> sunflower, doghouse -> dog + house)
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# --------------------------------------------------------------------------
# Irregular inflections: form -> (lemma, what the form is)
# --------------------------------------------------------------------------

_IRREGULAR_VERBS = """
arise arose arisen | awake awoke awoken | be was,were,am,is,are,being been |
bear bore born,borne | beat beat beaten | become became become | begin began begun |
bend bent bent | bet bet bet | bid bid bid | bind bound bound | bite bit bitten |
bleed bled bled | blow blew blown | break broke broken | breed bred bred |
bring brought brought | build built built | burn burnt burnt | burst burst burst |
buy bought bought | catch caught caught | choose chose chosen | cling clung clung |
come came come | cost cost cost | creep crept crept | cut cut cut | deal dealt dealt |
dig dug dug | do did,does,doing done | draw drew drawn | dream dreamt dreamt |
drink drank drunk | drive drove driven | dwell dwelt dwelt | eat ate eaten |
fall fell fallen | feed fed fed | feel felt felt | fight fought fought | find found found |
flee fled fled | fling flung flung | fly flew flown | forbid forbade forbidden |
forget forgot forgotten | forgive forgave forgiven | freeze froze frozen | get got gotten |
give gave given | go went,goes gone | grind ground ground | grow grew grown |
hang hung hung | have had,has,having had | hear heard heard | hide hid hidden |
hit hit hit | hold held held | hurt hurt hurt | keep kept kept | kneel knelt knelt |
know knew known | lay laid laid | lead led led | lean leant leant | leap leapt leapt |
learn learnt learnt | leave left left | lend lent lent | let let let | lie lay,lying lain |
light lit lit | lose lost lost | make made made | mean meant meant | meet met met |
mistake mistook mistaken | misunderstand misunderstood misunderstood | overcome overcame overcome |
pay paid paid | prove proved proven | put put put | quit quit quit | read read read |
rid rid rid | ride rode ridden | ring rang rung | rise rose risen | run ran run |
say said said | see saw seen | seek sought sought | sell sold sold | send sent sent |
set set set | sew sewed sewn | shake shook shaken | shed shed shed | shine shone shone |
shoot shot shot | show showed shown | shrink shrank shrunk | shut shut shut |
sing sang sung | sink sank sunk | sit sat sat | slay slew slain | sleep slept slept |
slide slid slid | sling slung slung | slit slit slit | smell smelt smelt | sow sowed sown |
speak spoke spoken | speed sped sped | spell spelt spelt | spend spent spent |
spill spilt spilt | spin spun spun | spit spat spat | split split split | spoil spoilt spoilt |
spread spread spread | spring sprang sprung | stand stood stood | steal stole stolen |
stick stuck stuck | sting stung stung | stink stank stunk | stride strode stridden |
strike struck struck | string strung strung | strive strove striven | swear swore sworn |
sweep swept swept | swell swelled swollen | swim swam swum | swing swung swung |
take took taken | teach taught taught | tear tore torn | tell told told |
think thought thought | throw threw thrown | thrust thrust thrust | tread trod trodden |
understand understood understood | undertake undertook undertaken | upset upset upset |
wake woke woken | wear wore worn | weave wove woven | weep wept wept | win won won |
wind wound wound | withdraw withdrew withdrawn | wring wrung wrung | write wrote written |
can could | will would | shall should | may might
"""

_IRREGULAR_NOUNS = """
man men | woman women | child children | person people | mouse mice | louse lice |
goose geese | tooth teeth | foot feet | ox oxen | die dice | penny pence |
cactus cacti | fungus fungi | nucleus nuclei | radius radii | stimulus stimuli |
syllabus syllabi | alumnus alumni | focus foci | octopus octopi |
analysis analyses | crisis crises | thesis theses | basis bases | diagnosis diagnoses |
hypothesis hypotheses | parenthesis parentheses | axis axes | oasis oases | ellipsis ellipses |
phenomenon phenomena | criterion criteria | datum data | medium media | bacterium bacteria |
curriculum curricula | memorandum memoranda | stratum strata | millennium millennia |
appendix appendices | index indices | matrix matrices | vertex vertices | vortex vortices |
formula formulae | antenna antennae | larva larvae | vertebra vertebrae | alga algae |
knife knives | wife wives | life lives | leaf leaves | loaf loaves | half halves |
calf calves | wolf wolves | shelf shelves | thief thieves | self selves | elf elves |
scarf scarves | hoof hooves | wharf wharves
"""

_IRREGULAR_ADJECTIVES = """
good better best | well better best | bad worse worst | ill worse worst |
far farther,further farthest,furthest | little less least | many more most | much more most |
old elder eldest
"""

_PRONOUN_FORMS = """
I me,my,mine,myself | you your,yours,yourself,yourselves | he him,his,himself |
she her,hers,herself | it its,itself | we us,our,ours,ourselves |
they them,their,theirs,themselves
"""


def _build_irregulars() -> dict:
    table = {}

    def add(form: str, lemma: str, label: str) -> None:
        table.setdefault(form.lower(), (lemma, label))

    for entry in _IRREGULAR_VERBS.split("|"):
        parts = entry.split()
        if len(parts) == 2:  # modal verbs: can could
            add(parts[1], parts[0], "past tense")
            continue
        if len(parts) != 3:
            continue
        lemma, past, participle = parts
        for f in past.split(","):
            add(f, lemma, "past tense" if f not in ("is", "are", "am", "does", "goes", "has", "doing", "having", "being", "lying")
                else ("-ing form" if f.endswith("ing") else "present tense"))
        for f in participle.split(","):
            add(f, lemma, "past participle")
    for entry in _IRREGULAR_NOUNS.split("|"):
        parts = entry.split()
        if len(parts) == 2:
            add(parts[1], parts[0], "plural")
    for entry in _IRREGULAR_ADJECTIVES.split("|"):
        parts = entry.split()
        if len(parts) == 3:
            for f in parts[1].split(","):
                add(f, parts[0], "comparative")
            for f in parts[2].split(","):
                add(f, parts[0], "superlative")
    for entry in _PRONOUN_FORMS.split("|"):
        parts = entry.split()
        if len(parts) == 2:
            for f in parts[1].split(","):
                add(f, parts[0], "form")
    return table


IRREGULAR = _build_irregulars()

# --------------------------------------------------------------------------
# Contractions
# --------------------------------------------------------------------------

SPECIAL_CONTRACTIONS = {
    "can't": ["can", "not"], "cannot": ["can", "not"], "won't": ["will", "not"],
    "shan't": ["shall", "not"], "ain't": ["am", "not"], "let's": ["let", "us"],
    "o'clock": ["of", "clock"], "y'all": ["you", "all"], "ma'am": ["madam"],
    "gonna": ["going", "to"], "wanna": ["want", "to"], "gotta": ["got", "to"],
}
# How to phrase the full form, where it differs from just joining the parts.
CONTRACTION_DISPLAY = {"o'clock": "of the clock", "y'all": "you all", "ma'am": "madam"}
CONTRACTION_SUFFIXES = [
    ("n't", "not"), ("'re", "are"), ("'m", "am"), ("'ll", "will"),
    ("'ve", "have"), ("'d", "would"), ("'s", "is"),
]

# --------------------------------------------------------------------------
# British <-> American spelling patterns: (ending, replacement)
# --------------------------------------------------------------------------

SPELLING_RULES = [
    ("isation", "ization"), ("isations", "izations"), ("ise", "ize"), ("ised", "ized"),
    ("ises", "izes"), ("ising", "izing"), ("iser", "izer"), ("yse", "yze"), ("ysed", "yzed"),
    ("our", "or"), ("ours", "ors"), ("oured", "ored"), ("ouring", "oring"), ("ourite", "orite"),
    ("ourful", "orful"), ("ourable", "orable"),
    ("tre", "ter"), ("tres", "ters"), ("bre", "ber"), ("ogue", "og"), ("ogues", "ogs"),
    ("ence", "ense"), ("lled", "led"), ("lling", "ling"), ("ller", "ler"),
    ("ize", "ise"), ("or", "our"), ("er", "re"), ("og", "ogue"),
]


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


# --------------------------------------------------------------------------
# Results
# --------------------------------------------------------------------------

@dataclass
class Resolution:
    """How a word was matched to dataset headwords.

    kind: "exact" | "normalized" | "inflection" | "spelling" | "contraction"
          | "derivation" | "compound"
    parts: the headword(s) whose histories make up this word's history.
    """
    kind: str
    parts: List[str]
    note: str = ""
    labels: List[str] = field(default_factory=list)  # role of each part


class EnglishResolver:
    """Maps any English word onto English headwords in the dataset."""

    MIN_AFFIX_USES = 20    # an affix must help form this many English words
    MIN_BASE_WEIGHT = 3    # a base word in a derivation must be this well documented
    MIN_PART_WEIGHT = 3    # ...and each half of a compound

    def __init__(self, english_terms: Dict[str, int], affix_uses: Optional[Dict[str, int]] = None) -> None:
        # english_terms: headword -> weight (how many etymology rows it has).
        # affix_uses: English affix -> how many English words it helps form.
        self.weights: Dict[str, int] = {}
        self.lower: Dict[str, str] = {}       # lowercase -> best headword
        self.unaccented: Dict[str, str] = {}  # accent-free lowercase -> headword
        self.joined: Dict[str, str] = {}      # "bingewatch" -> "binge-watch"
        for t, w in english_terms.items():
            if (" " in t or "-" in t.strip("-")) and not self._is_affix(t):
                key = re.sub(r"[\s\-]", "", t.lower())
                if w > english_terms.get(self.joined.get(key, ""), -1):
                    self.joined[key] = t
            self.weights[t] = w
            lc = t.lower()
            cur = self.lower.get(lc)
            # Prefer the all-lowercase spelling (polish over Polish), then weight.
            if cur is None or (t == lc) > (cur == lc) or ((t == lc) == (cur == lc) and w > self.weights[cur]):
                self.lower[lc] = t
            plain = strip_accents(lc)
            if plain != lc:
                self.unaccented.setdefault(plain, t)
        uses = affix_uses or {}

        def productive(t: str) -> bool:
            return len(t) >= 3 and (not uses or uses.get(t, 0) >= self.MIN_AFFIX_USES)

        self.prefixes = sorted((t for t in self.weights if t.endswith("-") and not t.startswith("-")
                                and productive(t)), key=len, reverse=True)
        self.suffixes = sorted((t for t in self.weights if t.startswith("-") and not t.endswith("-")
                                and productive(t)), key=len, reverse=True)
        # Headwords by first letter, for spelling suggestions. Built here,
        # not lazily, so the resolver is safe to share between threads.
        self._by_initial: Dict[str, List[str]] = {}
        for lc in self.lower:
            if not self._is_affix(lc):
                self._by_initial.setdefault(strip_accents(lc[:1]), []).append(lc)

    # ------------------------------------------------------------ lookups
    @staticmethod
    def _is_affix(t: str) -> bool:
        return t.startswith("-") or t.endswith("-")

    def _strict(self, word: str) -> Optional[str]:
        """word itself, if it is a headword with exactly this spelling."""
        return word if word in self.weights and not self._is_affix(word) else None

    def _any_case(self, word: str) -> Optional[str]:
        hit = self.lower.get(word.lower())
        return hit if hit and not self._is_affix(hit) else None

    def _lemma_word(self, lemma: str) -> Optional[str]:
        """A generated lemma (always lowercase) as a headword; also matches
        headwords written with a hyphen or space (bingewatch -> binge-watch)."""
        return self._strict(lemma) or self._any_case(lemma) or self.joined.get(lemma.lower())

    def weight(self, headword: str) -> int:
        return self.weights.get(headword, 0)

    # ------------------------------------------------------------ steps
    @staticmethod
    def normalize(word: str) -> List[str]:
        """Spelling-level variants of the input, most faithful first."""
        w = word.strip().replace("’", "'").replace("‘", "'").replace("`", "'")
        w = re.sub(r"\s+", " ", w).strip(" .,!?;:\"()[]{}")
        out = [w]
        if re.search(r"\s*'n'\s*", w):
            out.append(re.sub(r"\s*'n'\s*", " and ", w))
        out += [w.replace("-", ""), w.replace("-", " "), w.replace(" ", ""), w.replace(" ", "-")]
        return [v for v in dict.fromkeys(out) if v]

    def inflections(self, word: str) -> List[Tuple[str, str]]:
        """Possible (lemma, label) pairs for a regularly inflected form."""
        return list(dict.fromkeys((lemma, label) for lemma, label, _ in self._inflect(word)))

    def _inflect(self, word: str) -> List[Tuple[str, str, bool]]:
        """Like inflections(), with a third value: True for a less likely
        reading of the spelling (e.g. "rat" for "rated")."""
        w = word.lower()
        out: List[Tuple[str, str]] = []
        if w.endswith("'s") or w.endswith("s'"):
            out.append((w[:-2] if w.endswith("'s") else w[:-1], "possessive"))
        n = len(w)
        secondary: set = set()

        def doubled(stem: str) -> bool:
            return len(stem) >= 3 and stem[-1] == stem[-2] and stem[-1] not in "aeiouslz"

        def short_cvc(stem: str) -> bool:
            # e.g. "rat", "hop", "scar": had the base really ended like this,
            # its final consonant would have doubled (ratted, hopping), so an
            # undoubled form means a silent e was dropped (rated, hoping).
            return (2 <= len(stem) <= 5 and stem[-1] not in "aeiouwxy"
                    and stem[-2] in "aeiou" and (len(stem) == 2 or stem[-3] not in "aeiou"))

        def verb_stems(stem: str, label: str) -> List[Tuple[str, str]]:
            """Base forms for a stem left after removing -ed / -ing / -er / -est.
            The second one is the less likely reading."""
            if len(stem) >= 3 and stem[-1] == stem[-2] and stem[-1] in "lsz":
                # call/calling but also control/controlling: both readings are
                # common, so neither is marked less likely.
                return [(stem, label), (stem[:-1], label)]
            if doubled(stem):
                first, second = stem[:-1], stem
            elif short_cvc(stem):
                first, second = stem + "e", stem
            else:
                first, second = stem, stem + "e"
            secondary.add((second, label))
            return [(first, label), (second, label)]

        if n > 3 and w.endswith("ies"):
            out.append((w[:-3] + "y", "plural or present tense"))
        if n > 3 and w.endswith("ves"):
            out += [(w[:-3] + "f", "plural"), (w[:-3] + "fe", "plural")]
        if n > 3 and w.endswith("es"):
            stem = w[:-2]
            # -es only follows sibilants and some -o words (boxes, heroes);
            # otherwise the e belongs to the base (rates -> rate).
            if stem.endswith(("s", "x", "z", "ch", "sh")) or (stem.endswith("o") and len(stem) >= 3):
                out.append((stem, "plural or present tense"))
            out.append((w[:-1], "plural or present tense"))
        if n > 2 and w.endswith("s") and not w.endswith("ss"):
            out.append((w[:-1], "plural or present tense"))
        if n > 4 and w.endswith("ied"):
            out.append((w[:-3] + "y", "past tense"))
        if n > 3 and w.endswith("ed"):
            stem = w[:-2]
            out += verb_stems(stem, "past tense")
            if stem.endswith("ck"):
                out.append((stem[:-1], "past tense"))  # panicked -> panic
        if n > 4 and w.endswith("ying"):
            out.append((w[:-4] + "ie", "-ing form"))
        if n > 4 and w.endswith("ing"):
            stem = w[:-3]
            out += verb_stems(stem, "-ing form")
            if stem.endswith("ck"):
                out.append((stem[:-1], "-ing form"))
        for suf, label in (("iest", "superlative"), ("ier", "comparative")):
            if n > len(suf) + 1 and w.endswith(suf):
                out.append((w[:-len(suf)] + "y", label))
        for suf, label in (("est", "superlative"), ("er", "comparative")):
            if n > len(suf) + 2 and w.endswith(suf):
                out += verb_stems(w[:-len(suf)], label)
        # A reading that another rule also produces as its first choice is not secondary.
        primary = [p for p in out if p not in secondary]
        return [(lemma, label, (lemma, label) in secondary and (lemma, label) not in primary)
                for lemma, label in dict.fromkeys(out)]

    def spellings(self, word: str) -> List[str]:
        """British/American (and other) spelling variants."""
        w = word.lower()
        out = []
        for end, repl in SPELLING_RULES:
            if w.endswith(end) and len(w) > len(end) + 1:
                out.append(w[: -len(end)] + repl)
        # foetus -> fetus, paediatric -> pediatric, but not shoes -> shes.
        if len(w) >= 6:
            v = re.sub(r"(?<=\w)(ae|oe)(?=[bcdfghjklmnpqrstvz])", "e", w)
            if v != w:
                out.append(v)
        return list(dict.fromkeys(out))

    def contraction(self, word: str) -> Optional[Tuple[List[str], str]]:
        """(parts, the full phrase) for a contraction."""
        w = word.lower()
        if w in SPECIAL_CONTRACTIONS:
            parts = SPECIAL_CONTRACTIONS[w]
            return parts, CONTRACTION_DISPLAY.get(w, " ".join(parts))
        for end, full in CONTRACTION_SUFFIXES:
            if w.endswith(end) and len(w) > len(end):
                parts = [w[: -len(end)], full]
                return parts, " ".join(parts)
        return None

    def _candidates(self, word: str) -> List[Tuple[str, str, str]]:
        """Every (headword, label, via) that a regular inflection or spelling
        variant of word leads to."""
        # Each candidate carries a factor: 1 for a direct reading, less for
        # a less likely one (see _best).
        out = []
        out += self._readings(word, "", 1.0)
        for lemma, _label, second in self._inflect(word):
            if not second and not self._lemma_word(lemma) and lemma.endswith(("ing", "er", "ed")):
                # Two steps: encodings -> encoding -> encode.
                out += [(h, "form", "", f * 0.5) for h, _l, _v, f in self._readings(lemma, "", 1.0)]
        for variant in self.spellings(word):
            hit = self._lemma_word(variant)
            if hit:
                out.append((hit, "spelling", variant, 0.5))
            out += self._readings(variant, variant, 0.5)
        return out

    def _readings(self, word: str, via: str, factor: float):
        """Headwords that regular inflection rules lead to from word. A less
        likely reading of the spelling ("rat" for "rated") is scaled down,
        but only when the likelier reading is also a real word."""
        hits = []
        for lemma, label, second in self._inflect(word):
            hit = self._lemma_word(lemma)
            if hit:
                hits.append((hit, label, second))
        has_primary = any(not second for _, _, second in hits)
        return [(hit, label, via, factor * (0.2 if second and has_primary else 1.0))
                for hit, label, second in hits]

    def _best(self, candidates) -> Optional[Tuple[str, str, str]]:
        # The best-documented headword wins ("realize", via realised ->
        # realized, over the obscure "realis"), scaled by how likely the
        # reading is: "rated" is "rate", not "rat"; "polling" is "poll",
        # not a spelling variant of "poling".
        if not candidates:
            return None

        def score(ic):
            i, (head, _label, _via, factor) = ic
            return (self.weight(head) * factor, -i)

        head, label, via, _ = max(enumerate(candidates), key=score)[1]
        return head, label, via

    def _lemma(self, word: str) -> Optional[Tuple[str, str]]:
        """(headword, label) for word itself, an inflection, or a spelling variant."""
        hit = self._strict(word) or self._strict(word.lower())
        if hit and not (self.weight(hit) < self.MIN_BASE_WEIGHT and word.lower() in IRREGULAR):
            # (A thinly documented "written" gives way to "write" below.)
            return hit, ""
        if word.lower() in IRREGULAR:
            lemma, label = IRREGULAR[word.lower()]
            hit = self._lemma_word(lemma)
            if hit:
                return hit, label
        hit = self._any_case(word)
        if hit:
            return hit, ""
        best = self._best(self._candidates(word))
        return (best[0], best[1]) if best else None

    def _good_base(self, head: str) -> bool:
        return len(head) >= 3 and self.weight(head) >= self.MIN_BASE_WEIGHT

    def _derivation(self, word: str, depth: int = 0) -> Optional[List[Tuple[str, str]]]:
        """Split into [(part, role)] using the dataset's own English affixes.
        Prefers two parts over three, then the longest recognised base."""
        w = word.lower()
        best: Optional[Tuple[Tuple[int, int], List[Tuple[str, str]]]] = None

        def consider(base_len: int, parts: List[Tuple[str, str]]) -> None:
            nonlocal best
            key = (-len(parts), base_len)
            if best is None or key > best[0]:
                best = (key, parts)

        for suf in self.suffixes:
            core = suf[1:]
            if not w.endswith(core) or len(w) - len(core) < 3:
                continue
            stem = w[: -len(core)]
            candidates = [stem, stem + "e"]
            if stem.endswith("i"):
                candidates.append(stem[:-1] + "y")
            if len(stem) >= 3 and stem[-1] == stem[-2]:
                candidates.append(stem[:-1])
            for base in candidates:
                hit = self._lemma(base)
                if hit and self._good_base(hit[0]):
                    consider(len(hit[0]), [(hit[0], "base"), (suf, "suffix")])
                    break
        for pre in self.prefixes:
            core = pre[:-1]
            if not w.startswith(core) or len(w) - len(core) < 3 or len(core) < 2:
                continue
            rest = w[len(core):].lstrip("-")
            hit = self._lemma(rest)
            if hit and self._good_base(hit[0]):
                consider(len(hit[0]), [(pre, "prefix"), (hit[0], "base")])
            elif depth < 1:
                inner = self._derivation(rest, depth + 1)
                if inner:
                    consider(max(len(p) for p, r in inner if r == "base"),
                             [(pre, "prefix")] + inner)
        return best[1] if best else None

    def _compound(self, word: str) -> Optional[List[str]]:
        w = word.lower()
        if " " in w or "-" in w:
            pieces = [p for p in re.split(r"[\s\-]+", w) if p]
            heads = [self._lemma(p) for p in pieces]
            return [h[0] for h in heads] if all(heads) else None
        best = None
        for i in range(3, len(w) - 2):
            a, b = self._strict(w[:i]), self._lemma(w[i:])
            # Both halves must be ordinary, reasonably documented words.
            if (a and b and b[0] == b[0].lower()
                    and self.weight(a) >= self.MIN_PART_WEIGHT and self.weight(b[0]) >= self.MIN_PART_WEIGHT):
                score = min(len(a), len(b[0]))
                if best is None or score > best[0]:
                    best = (score, [a, b[0]])
        return best[1] if best else None

    def resolve(self, word: str) -> Optional[Resolution]:
        """Match an English word to the headword(s) that explain it."""
        forms = self.normalize(word)
        if not forms:
            return None
        original = forms[0]

        # 1. The word itself (capitalized input such as "Dog" also matches "dog").
        hit = self._strict(original)
        if hit:
            return Resolution("exact", [hit])
        if original != original.lower():
            hit = self._strict(original.lower()) or self._any_case(original)
            if hit:
                return Resolution("exact", [hit])

        # 2. Punctuation and spacing variants (e-mail -> email).
        for form in forms[1:]:
            hit = self._strict(form) or self._strict(form.lower())
            if hit:
                return Resolution("normalized", [hit], f"“{original}” is listed in the dataset as “{hit}”.")

        # 3. Irregular forms (ran -> run, geese -> goose).
        for form in forms:
            if form.lower() in IRREGULAR:
                lemma, label = IRREGULAR[form.lower()]
                hit = self._lemma_word(lemma)
                if hit:
                    return Resolution("inflection", [hit], _inflection_note(original, hit, label), [label])

        # 4. Regular inflections, spelling variants, and the same word with
        #    different capitals (london -> London), best-documented first, so
        #    "walks" goes to "walk" rather than the surname "Walks".
        candidates = [c for form in forms for c in self._candidates(form)]
        hit = self._any_case(original)
        if hit:
            candidates.insert(0, (hit, "case", "", 1.0))
        best = self._best(candidates)
        if best:
            hit, label, via = best
            if label == "case":
                return Resolution("normalized", [hit], f"“{original}” is listed in the dataset as “{hit}”.")
            if label == "spelling":
                return Resolution("spelling", [hit], f"“{original}” is a spelling variant of “{hit}”.",
                                  ["spelling variant"])
            if via:
                return Resolution("spelling", [hit],
                                  f"“{original}” is a spelling variant of “{via}”, {_describe(label)} “{hit}”.",
                                  ["spelling variant"])
            return Resolution("inflection", [hit], _inflection_note(original, hit, label), [label])

        # 6. Contractions (they're -> they + are).
        for form in forms:
            found = self.contraction(form)
            if found:
                parts, phrase = found
                heads = [self._lemma(p) for p in parts]
                if all(heads):
                    words = [h[0] for h in heads]
                    return Resolution("contraction", words,
                                      f"“{original}” is a contraction of “{phrase}”.", ["part"] * len(words))

        # 7. Accents (cafe -> café, naïve -> naive).
        plain = strip_accents(original.lower())
        hit = self._any_case(plain) or self.unaccented.get(plain)
        if hit:
            return Resolution("normalized", [hit], f"“{original}” is listed in the dataset as “{hit}”.")

        # 8. Not in the dataset in any form: analyse it into parts, either
        #    prefixes/suffixes (unhappiness -> unhappy + -ness) or two words
        #    (doghouse -> dog + house), on the word and on its possible
        #    lemmas (overthinking -> overthink). The analysis whose parts are
        #    best documented wins; affix analyses get a head start, so
        #    "package" is pack + -age rather than pack + age.
        options = []
        for form in forms:
            for candidate, label in [(form, "")] + self.inflections(form):
                parts = self._derivation(candidate)
                if parts:
                    options.append((2.0 * self._strength([p for p, _ in parts]), "derivation",
                                    [p for p, _ in parts], [r for _, r in parts], candidate, label))
                words = self._compound(candidate)
                if words:
                    options.append((self._strength(words), "compound", words, ["part"] * len(words),
                                    candidate, label))
        if options:
            _, kind, names, roles, candidate, label = max(options, key=lambda o: o[0])
            built = " + ".join(names)
            what = "built from" if kind == "derivation" else "a compound of"
            lead = (f"“{original}” is {_describe(label)} “{candidate}”, which looks like it is {what} {built}."
                    if label else f"“{original}” looks like it is {what} {built}.")
            return Resolution(kind, names,
                              lead + f" The dataset has no entry for “{candidate}” itself, "
                                     f"so this traces the history of those parts.", roles)
        return None

    def _strength(self, parts: List[str]) -> float:
        """How trustworthy an analysis into parts is: its weakest word's
        documentation, spread over how many pieces it needed."""
        words = [p for p in parts if not self._is_affix(p)]
        if not words:
            return 0.0
        return min(self.weight(p) for p in words) / max(1, len(parts) - 1)

    # ------------------------------------------------------------ suggestions
    def suggest(self, word: str, n: int = 6, cutoff: float = 0.75) -> List[str]:
        """Close English headwords, for misspellings. Better-documented
        (usually more common) words are listed first among close matches."""
        w = strip_accents(word.strip().lower())
        if not w:
            return []
        # Also try the word's possible base forms, so "mispelled" (via
        # "mispell") finds "misspell".
        scored: Dict[str, float] = {}
        for probe in [w] + [lemma for lemma, _ in self.inflections(w)]:
            pool = [t for t in self._by_initial.get(probe[:1], []) if abs(len(t) - len(probe)) <= 2]
            for m in difflib.get_close_matches(probe, pool, n=n * 2, cutoff=cutoff):
                if m != w and m != probe:
                    ratio = round(difflib.SequenceMatcher(None, probe, m).ratio(), 1)
                    scored[m] = max(scored.get(m, 0.0), ratio)
        # Closest first; then ordinary lowercase words before proper nouns;
        # then the better documented (usually more common) word.
        ranked = sorted(scored, key=lambda m: (-scored[m], self.lower[m] != m, -self.weight(self.lower[m])))
        return [self.lower[m] for m in ranked[:n]]


def _describe(label: str) -> str:
    return {
        "plural": "the plural of",
        "plural or present tense": "a plural or present-tense form of",
        "present tense": "a present-tense form of",
        "past tense": "a past-tense form of",
        "past participle": "the past participle of",
        "-ing form": "the -ing form of",
        "comparative": "the comparative of",
        "superlative": "the superlative of",
        "possessive": "the possessive of",
        "form": "a form of",
        "spelling": "a spelling variant of",
    }.get(label, "a form of")


def _inflection_note(original: str, lemma: str, label: str) -> str:
    return f"“{original}” is {_describe(label)} “{lemma}”, so its history is the history of “{lemma}”."
