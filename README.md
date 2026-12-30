# Sourcewright

Live @ https://sourcewright.onrender.com/

<img width="1312" height="895" alt="Screenshot 2026-12-26 at 3 46 27 AM" src="https://github.com/user-attachments/assets/111919d1-ac61-4376-8681-2ca257b9f0b5" />
<img width="1220" height="905" alt="Screenshot 2026-12-26 at 3 47 22 AM" src="https://github.com/user-attachments/assets/8c513b0c-80a4-4c74-a4a5-a61bfdca0046" />


Give it a topic and a team of agents returns a researched, cited and reviewed document: either a technical blog article or a research report. Built with LangGraph, OpenAI, Tavily and Streamlit.

## Pipeline

```mermaid
flowchart LR
    START([Topic]) --> R[Router]
    R -- needs research --> S[Searcher] --> RD[Reader] --> P[Planner]
    R -- evergreen --> P
    P -- one per section --> W[Writers x N] --> A[Assembler] --> C[Critic]
    C -- below target --> V[Reviser] --> C
    C -- good enough --> F[Publisher] --> END([Document])
```

| Agent | What it does |
|---|---|
| Router | Picks `closed_book`, `hybrid` or `open_book` and writes the search queries |
| Searcher | Runs the queries in parallel and removes duplicate URLs |
| Reader | Chooses up to 4 of the best sources and reads the full pages |
| Planner | Builds a typed outline for the chosen format |
| Writers | Draft all sections in parallel, each with the sources closest to its section |
| Assembler | Merges sections and removes any link that research did not find |
| Critic | Scores the draft out of 10 with strengths, improvements and a verdict |
| Reviser | Rewrites using the feedback; the highest scoring draft is kept |
| Publisher | Adds the source list, then saves the run |

## Highlights

- **Adaptive research:** every run is researched by default, and you can let evergreen topics skip the web, news topics use sources from the last 7 days and widen the search if there are none.
- **Checked citations:** links are verified in code against the collected sources, not left to the model.
- **Self-review loop:** you set the target score and the maximum number of revisions.
- **Safe page reading:** only public web addresses are fetched, with time and size limits.
- **Live progress:** the web app shows the text as it is written beside a flow diagram of the pipeline, with the time each step took.
- **Result dashboard:** a critic score dial, charts for words, sources and drafts, and the score history.
- **Private history and export:** each browser sees only its own runs, can clear them, and they expire after 7 days. Markdown downloads.
- **Hybrid retrieval:** pages are cut into passages; keyword and pgvector search are combined and reordered by a cross-encoder, so each writer gets the passages that fit its section.
- **Streaming API with session memory:** `POST /v1/reports` sends progress and draft text as server-sent events, and a session id lets a follow-up build on earlier topics.
- **Tracing and evaluation:** optional LangSmith tracing, Promptfoo cases for the critic and citation judge, and a live evaluation that records citation support, time to first text and cost.
- **Bounded cost:** 3 runs an hour and 8 a day per internet address, 40 a day for the site, two at a time. Topics up to 200 characters, at most 8 sections and 3 revisions.

How it works, why it was built this way, how it can fail and what has been measured: [docs/DOCUMENTATION.md](docs/DOCUMENTATION.md) ([PDF](docs/DOCUMENTATION.pdf)).

## Setup

Requires Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then add your keys
```

| Key | Needed for |
|---|---|
| `OPENAI_API_KEY` | Required |
| `TAVILY_API_KEY` | Web research. Without it, documents are written with no sources, and news topics stop with a message |

On Streamlit Community Cloud, add the same keys under **App settings, Secrets** and set the main file to `app.py`.

### API and Docker

```bash
uvicorn api:app                  # needs API_KEY; send it as X-API-Key
docker build -t sourcewright . && docker run --env-file .env -p 8000:8000 sourcewright
```

```bash
curl -N http://localhost:8000/v1/reports -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"topic": "How vector databases work"}'
```

### Rate limit storage (optional, recommended for a public site)

1. Run `sql/usage.sql` (and `sql/retrieval.sql` for pgvector search) in the Supabase SQL editor.
2. Set `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` (the service key, kept on the server only).

Without them the app works and counts in memory, which resets on restart. All settings and the checks to make after deploying are in [section 17 of the documentation](docs/DOCUMENTATION.md#17-settings-running-testing-and-deploying).

## Usage

```bash
streamlit run app.py
python cli.py "How vector databases work"
python cli.py "Fusion energy progress" --format report
```

Command line runs are saved to `outputs/<timestamp>-<title>/`. Web runs are saved to `outputs/<visitor hash>/<timestamp>-<title>/`.

## Tests and evaluation

The tests use fake model and web responses, so they need no keys.

```bash
pip install -r requirements-dev.txt
pytest
python eval/measure.py          # calls, text sent and time per stage, with simulated delays
python eval/run.py              # source choice and claim support on labelled fixtures
python eval/run.py --live       # the same on real topics, needs keys and costs money
npx promptfoo@latest eval -c eval/promptfoo/promptfooconfig.yaml   # critic and citation judge, needs a key
```

## Project structure

```
app.py               Web app
api.py               Streaming REST API
cli.py               Command line
ui/                  Styling, live pipeline graph, result charts
sourcewright/
  graph.py           Pipeline wiring
  nodes.py           The agents
  prompts.py         Agent instructions
  models.py          Schemas and state
  llm.py             Model calls
  web.py             Search, page reading and cache
  retrieval.py       Passage search and reranking
  memory.py          Session memory
  storage.py         Private saved runs
  limits.py          Rate limits
  visitor.py         Anonymous per browser identity
  citations.py       Link checks and source list
  formatting.py      Maths and punctuation cleanup
  timing.py          Time per stage
  config.py          Settings and caps
sql/                 Rate limit and passage tables for Supabase
eval/                Measurement and evaluation
tests/               Offline tests
docs/                Documentation
scripts/             Builds the documentation PDF
```

## Limitations

- Link checking confirms that a cited page was found by research, not that it supports the exact claim.
- Pages that need JavaScript or are not HTML fall back to the search snippet.
- A full run makes many model calls (at most 18), so cost grows with section count and revisions.
- Real quality, speed and cost have not been measured yet.
