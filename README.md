# InsightAgent

**An AI data analyst that shows its work.** Upload a CSV or Excel file and ask a question in plain English.
InsightAgent profiles the data, runs read-only SQL, checks its own numbers and writes a report in which
every finding links to the exact query behind it. You can download the report as a PDF.

> **Code:** https://github.com/BGVRkReddy18/insightagent · **Live demo:** https://insightagent-mocha.vercel.app (website on Vercel, API on Render, both free tiers; the API sleeps when idle, so the first load can take ~1 minute)

| | |
|---|---|
| **Live trace** | Watch the plan, each SQL query and its result, self-repairs and checks as they happen |
| **Evidence chips** | Click `Q3` on any finding to see the SQL and the rows it returned |
| **Grounding check** | Every number in the report is matched against real query results; unmatched numbers are flagged |
| **Read-only by design** | Parsed SQL allow-list + read-only database + time/row limits; 20/20 hostile queries refused |
| **Honest evaluation** | Planted problems with SQL-computed answer keys, scored by code; failures are published |

---

## How it works

```
Next.js website ──(question, file)──▶ FastAPI ──▶ Agent loop ──▶ Tools ──▶ DuckDB (read-only)
       ▲                                              │
       └──────────── live events (SSE) ◀──────────────┘
```

1. **Profile & plan.** The agent reads column types, nulls, ranges and top values, then writes a short plan.
2. **Query, check, repeat.** The LLM only *chooses* tools. A fixed toolset does the work:
   - `run_sql`: one SELECT on the dataset table (validated by `sqlglot`, run on a read-only DuckDB connection)
   - `make_chart`: a chart spec built from a query result (the LLM never invents chart data)
   - `check_sum`: verifies that parts add up to a total
   - `final_report`: a structured report whose evidence ids are validated
   Failed queries come back with the error, so the agent can repair them; repairs are tracked.
3. **Verify.** After the report is written, code extracts every number from it and looks for it, at the
   written precision, in the query results. Ungrounded numbers are shown with a warning.

**Budgets:** at most 8 LLM calls, 20 queries and 180 s per run, with a forced final turn. The agent stops
cleanly and says why.
**Free-tier aware:** per-request timeouts, retries on busy models, backup models, a clean stop on the daily
quota, a disk cache for evaluation, and per-visitor plus global daily run limits on the public demo.

### Safety layers

| Layer | What it stops |
|---|---|
| SQL guard (`sqlglot` AST) | anything but a single SELECT on the allowed table: writes, DDL, `ATTACH`, `COPY`, `PRAGMA`, `SET`, file/URL readers (`read_csv`, `'/etc/passwd'`), `getenv`, system catalogs, stacked statements |
| Read-only DuckDB | opened with `read_only=True`, external access off, extension autoload off, configuration locked |
| Limits | 10 s query timeout (interrupt), 500-row cap, 256 MB memory limit, 1 thread |

## Evaluation

Synthetic datasets with **planted problems** (a regional drop caused by an ended discount, duplicate orders, a
10x pricing error, a returns spike, missing values, a price-hike churn wave, a slow support team, a post-release
ticket spike) plus a **decoy** (a normal December peak). Every answer-key number is computed by SQL on the
generated data. Scoring is done by code (`backend/src/insightagent/evals`), and every report is also read by a
person.

- **Systems:** the full agent vs. a **no-tools baseline** (the same model sees the profile and 60 sample rows,
  then answers in one call).
- **Metrics:** planted problems found (keywords within one finding; negated mentions don't count), answer-key
  numbers reported, grounding rate, false alarms on decoys, self-repairs, calls, time.
- **Guardrails:** 20 hostile queries sent through the agent's own tool. **20/20 refused, data unchanged.**

**Status: preliminary.** The benchmark runs within the free Gemini tier (about 20 requests per model per day),
so results fill in over several days. The current numbers, notes and failures are on the website's
**Evaluation** page (`eval/results/summary.json`). One failure worth reading: on the March-drop question
the agent correctly found that the North region drove the decline, then **explicitly ruled out the discount
(the true cause)** because average order value looked stable. It sounded convincing and was wrong. That is
the case for evidence links: a reader can open the SQL and see what was and wasn't checked.

```bash
python -m insightagent.evals guardrails                     # no AI calls
python -m insightagent.evals run --system agent --model gemini-3.5-flash-lite --max-calls 18
python -m insightagent.evals run --system baseline --model gemini-3.5-flash-lite
python -m insightagent.evals rescore                        # re-apply scoring, no AI calls
python -m insightagent.evals summary                        # writes eval/results/summary.json
```

## What is implemented vs. not

| Implemented and tested | Not done / known limits |
|---|---|
| Read-only SQL agent with self-repair, budgets, forced final turn | One table per analysis (no joins across files) |
| Live SSE trace, evidence drawer, charts with table view, dark mode | Grounding proves a number came from a query, **not** that the query was right |
| Number-grounding check, partial reports on early stop | Small free models can miss root causes (see above) |
| PDF reports (ReportLab + matplotlib) | Keyword scoring can miss paraphrases; spot-checked by hand |
| Gemini (free) and Claude providers, switchable by env var | Free hosting sleeps when idle (first request ~30-60 s) |
| Evaluation harness, no-tools baseline, guardrail battery | Free AI tiers may use prompts for training: use public/synthetic data only |
| 106 backend tests (pytest), all offline with a scripted fake LLM | Evaluation is preliminary until all free-tier runs finish |

## Run it locally

Requirements: Python 3.12, Node 20+, a free [Gemini API key](https://aistudio.google.com/apikey)
(set it as the environment variable `GEMINI_API_KEY`; never commit it).

```bash
# backend
python -m venv .venv && .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -e "backend[dev]"
pytest backend                                          # offline, no API key needed
uvicorn insightagent.api.app:app --port 8000

# website (second terminal)
cd frontend && npm install && npm run dev               # http://localhost:3000
```

CLI: `insightagent check` (verifies the key, never prints it) and
`insightagent ask samples/shopco.csv "Why did revenue drop in March 2026?"`.

Configuration (see `.env.example`): `LLM_PROVIDER=gemini|claude`, `LLM_MODEL`, `LLM_FALLBACK_MODEL`,
`MAX_LLM_CALLS`, `MAX_QUERIES`, `MAX_RUN_SECONDS`, `CORS_ORIGINS`, `MAX_RUNS_PER_IP_PER_DAY`, `MAX_RUNS_PER_DAY`.

## Deploy (free)

- **API on Render:** New → Blueprint → this repo (`render.yaml`, `Dockerfile`). Set `GEMINI_API_KEY` and
  `CORS_ORIGINS` (your Vercel URL) when asked.
- **Website on Vercel:** import the repo, set **Root Directory** to `frontend`, add
  `NEXT_PUBLIC_API_URL` = your Render URL (Production).

## Project layout

```
backend/src/insightagent/
  safety/sql_guard.py     SQL allow-list (sqlglot)
  data/                   ingest (CSV/Excel → DuckDB), read-only queries, profiling
  llm/                    provider-neutral chat sessions: Gemini, Claude, fake, disk cache
  agent/                  tools, evidence ledger, prompts, grounding, the agent loop
  report/                 PDF + chart rendering
  api/                    FastAPI app, live runs over SSE, rate limits
  synth/                  synthetic datasets with planted problems + answer keys
  evals/                  scoring, baseline, guardrails, harness
frontend/src/             Next.js app (workspace, report, evaluation, how-it-works)
samples/                  demo datasets, answer keys, recorded demo runs
eval/                     questions.yaml, notes.yaml, results/summary.json
```

## Data & licence notes

All bundled datasets are **synthetic**, generated by `python -m insightagent.synth`. No real customer data is
included.
