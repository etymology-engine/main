# lang16-detector

A language detection model that classifies text into one of 16 languages:
Catalan (`ca`), Danish (`da`), German (`de`), Greek (`el`), English (`en`),
Esperanto (`eo`), Spanish (`es`), Finnish (`fi`), French (`fr`), Hungarian (`hu`),
Italian (`it`), Latin (`la`), Dutch (`nl`), Portuguese (`pt`), Swedish (`sv`),
and Chinese (`zh`).

This was taken and slightly modified from Nipunvardhan Naredla's `lang16-detector` project,
and restructured into an importable Python package.

## Usage as a module

```python
from lang16_detector import LanguageDetector

detector = LanguageDetector()

# Full probability distribution over all 16 languages
distribution = detector.detect("Bonjour, comment allez-vous ?")
# -> {"fr": 0.9940, "de": 0.0024, "it": 0.0020, ...}

# Single most likely language
lang = detector.predict("Bonjour, comment allez-vous ?")
# -> "fr"
```

## Usage as a CLI

```bash
python -m lang16_detector "Bonjour, comment allez-vous ?"
```

Prints the probability distribution, sorted from most to least likely:

```
fr: 0.9940
de: 0.0024
it: 0.0020
...
```

## Requirements

- `torch`
- `transformers`