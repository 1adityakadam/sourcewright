# Sourcewright

Live @ https://sourcewright.onrender.com/

<img width="2920" height="1634" alt="image" src="https://github.com/user-attachments/assets/af922408-085a-4a64-b555-9ebcb25c5c6e" />
<img width="2902" height="1554" alt="image" src="https://github.com/user-attachments/assets/35e6efc5-39e4-46ec-bf6c-46daee92639f" />
<img width="2884" height="1648" alt="image" src="https://github.com/user-attachments/assets/b0987d3d-0d9d-4374-9dda-0fe248cf216e" />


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
| Writers | Draft all sections in parallel |
| Assembler | Merges sections and removes any link that research did not find |
| Critic | Scores the draft out of 10 with strengths, improvements and a verdict |
| Reviser | Rewrites using the feedback; the highest scoring draft is kept |
| Publisher | Adds the source list, then saves the run |

## Highlights

- **Adaptive research:** every run is researched by default, and you can let evergreen topics skip the web, news topics use sources from the last 7 days and widen the search if there are none.
- **Checked citations:** links are verified in code against the collected sources, not left to the model.
- **Self-review loop:** you set the target score and the maximum number of revisions.
- **Safe page reading:** only public web addresses are fetched, with time and size limits.
- **Live progress:** the web app draws the pipeline as a graph that fills in as each agent works.
- **Result dashboard:** a critic score dial, charts for words, sources and drafts, and the score history.
- **History and export:** every run has its own folder, with Markdown downloads.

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

## Usage

```bash
streamlit run app.py
python cli.py "How vector databases work"
python cli.py "Fusion energy progress" --format report
```

Each run is saved to `outputs/<timestamp>-<title>/`.

## Tests

The tests use fake model and web responses, so they need no keys.

```bash
pip install -r requirements-dev.txt
pytest
```

## Project structure

```
app.py               Web app
cli.py               Command line
theme.py             Web app styling
graph_view.py        Live pipeline graph
dashboard.py         Result charts
sourcewright/
  graph.py           Pipeline wiring
  nodes.py           The agents
  prompts.py         Agent instructions
  models.py          Schemas and state
  web.py             Search and page reading
  citations.py       Link checks and source list
  formatting.py      Maths and punctuation cleanup
  storage.py         Saved runs
tests/               Offline tests
```

## Limitations

- Link checking confirms that a cited page was found by research, not that it supports the exact claim.
- Pages that need JavaScript or are not HTML fall back to the search snippet.
- A full run makes many model calls, so cost grows with section count and revisions.
