> [!NOTE]
> **AI Disclosure:** Parts of this codebase and documentation were generated or assisted by AI tools and reviewed by a human maintainer.


# Etymology Engine

Detect the language of a text, trace its etymology, and get an LLM verdict on where the word originates from.

The project combines three pieces:

1. **`lang16-detector`** — a neural language-detection model that classifies text into one of 16 languages (Catalan, Danish, German, Greek, English, Esperanto, Spanish, Finnish, French, Hungarian, Italian, Latin, Dutch, Portuguese, Swedish, Chinese).
2. **`semantic-search-engine`** — an offline etymology researcher built on the Wiktionary-derived [etymology-db](https://github.com/droher/etymology-db) dataset (4.2M+ word relations), reporting ancestry, source languages, roots, morphology, and descendants.
3. **An LLM** — an OpenAI-compatible API call that combines the detector's probability distribution with the etymology report to decide the language and origin of the input.

## Project structure

```
main/
├── README.md
├── src/
│   ├── etymology_engine.py      # Core pipeline: detect → research → LLM verdict
│   ├── app.py                   # Flask web UI
│   ├── templates/
│   │   └── index.html           # UI page (progress bar, results)
│   ├── requirements.txt         # Python dependencies
│   ├── Dockerfile               # Container image
│   ├── docker-compose.yml       # Container orchestration (volume for the DB)
│   ├── .dockerignore
│   ├── .env.example             # Configuration template (copy to .env)
│   ├── lang16-detector/         # Language detection module
│   └── semantic-search-engine/  # Etymology research module
```

## Prerequisites

- **Python 3.11+**
- **pip**
- **Docker** (optional, for the containerized version)
- **The etymology dataset** — download `etymology.csv` (or `etymology.csv.gz`) from [etymology-db](https://github.com/droher/etymology-db) and place it in `src/semantic-search-engine/data/`. The file is never modified; on first use it is indexed into a SQLite database (`etymology.db`, ~830 MB), which takes about 30 seconds. If the CSV is later replaced, the database is rebuilt automatically.
- **An OpenAI-compatible API key** — for the LLM verdict step.

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/etymology-engine/main.git
cd main
```

### 2. Install Python dependencies

```bash
pip install -r src/requirements.txt
```

This installs `flask`, `openai`, `python-dotenv`, `torch`, and `transformers`.

### 3. Configure the API

Copy the template and fill in your values:

```bash
cp src/.env.example src/.env
```

Edit `src/.env`:

```env
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_API_KEY=sk-your-real-key-here
OPENAI_MODEL=gpt-4o-mini
```

| Variable           | Description                                        | Default                    |
| ------------------ | -------------------------------------------------- | -------------------------- |
| `OPENAI_BASE_URL`  | Base URL of the OpenAI-compatible API              | `https://api.openai.com/v1` |
| `OPENAI_API_KEY`   | Your API key                                       | *(required)*               |
| `OPENAI_MODEL`     | Model to use for the verdict                       | `gpt-4o-mini`              |

## Usage

### As a Python function

```python
import sys
sys.path.insert(0, "src")

from etymology_engine import analyze

result = analyze("bonjour")
print(result["llm_verdict"])
```

`analyze(text)` returns a dict with:

- `input_text` — the original input
- `detection` — `{distribution, top_language_code, top_language}` (the probability distribution over the 16 languages)
- `etymology` — a list of etymology reports (ancestry tree, source languages, roots, morphology, descendants)
- `llm_verdict` — the LLM's JSON answer: `{language, confidence, origin, source_languages, reasoning}`

### As a CLI

```bash
python src/etymology_engine.py bonjour
```

Prints the full result as JSON.

### As a web UI (Flask)

```bash
cd src
python app.py
```

Then open <http://localhost:5000>. The page shows a progress bar while the etymology database is built on first launch, then lets you enter a word and see the detection distribution, etymology report, and LLM verdict.

### With Docker

```bash
cd src
# Make sure .env has your real OPENAI_API_KEY
docker compose up --build
```

Then open <http://localhost:5000>.

The first launch builds the etymology database and shows progress in the UI. The database is stored on a Docker volume (`etymology-data`), so it is **built once and reused across restarts** — subsequent starts are instant. The API key is passed at runtime via the environment, never baked into the image.

## How it works

1. **Detect** — the `lang16-detector` neural model produces a probability distribution over 16 languages for the input text.
2. **Research** — the top detected language is mapped to a full language name (e.g. `fr` → `French`), and the `semantic-search-engine` looks up the word's etymology in the database: ancestry chain, source languages, reconstructed roots, morphology, and descendants. If the word isn't found in the top language, it falls back to all languages.
3. **Verdict** — the input text, the detection distribution, and a summary of the etymology reports are sent to the LLM, which returns a structured JSON verdict on the language and origin.

## Notes

- The `etymology.csv` and `etymology.db` files are gitignored — they must be downloaded separately (see [Prerequisites](#prerequisites)).
- The `.env` file is gitignored — your API key is never committed.
- The Docker image does not contain the API key; it is injected at runtime via `docker compose` (which reads it from `.env`).
- The etymology database is built once and cached (locally in `src/semantic-search-engine/data/`, or on the Docker volume in containers), so restarts are fast.

## License

See [LICENSE](LICENSE).