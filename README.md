# ARTS

**Agentic Repo Test System** — LangGraph multi-agent pipeline that ingests a target repository, scores code risk with an ML model, runs retrieval-augmented research, and generates pytest files **inside your repo** under test.

**License:** [MIT](LICENSE) · **Status:** early open source — active development; [contributions welcome](CONTRIBUTING.md).

> **Before you run:** Read **[Limitations](#limitations)** (risk gate, Python-only scope, BYOR seeds, demo validation). Install **your target repo’s dependencies** in the same Python environment as ARTS so pytest can import them — see [docs/TARGET_REPO.md](docs/TARGET_REPO.md). Full pipeline and hybrid retrieval: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Demo

- **Quick overview (~5 min):** [LinkedIn walkthrough](https://www.linkedin.com/feed/update/urn:li:activity:7470499709799821313/)
- **Full system walkthrough (~30 min):** [YouTube](https://www.youtube.com/watch?v=hKFgm7mVf7I)

[![Full demo on YouTube](https://img.youtube.com/vi/hKFgm7mVf7I/hqdefault.jpg)](https://www.youtube.com/watch?v=hKFgm7mVf7I)

This is a **research / course-style** project, not a hosted SaaS. Expect a local CLI, Rich streaming output, and Postgres (pgvector embeddings, a BM25 table, and LangGraph checkpoints).

**Demo scope:** The LinkedIn/YouTube walkthroughs use the default agent task  
`Write unit tests for the file analysis_service/analysis.py`  
(that path lives in **your** `REPO_PATH`, not in ARTS). Those runs were **smoke / happy-path** only — **complex scenarios were not systematically tested** (large repos, deep integration, exhaustive edge cases). Review generated tests before you rely on them.

## Why ARTS? (and when to use something else)

**Modern IDE agents** (Cursor, Claude Code, Codex SDK, etc.) with **spawn/hooks** and **code coverage in CI** are often enough for day-to-day test generation and review. ARTS is **not** claiming to replace that workflow.

**ARTS is a reference / self-hosted pipeline** for teams or learners who want:

- **Bring-your-own-repo** ingestion with **hybrid retrieval** (Postgres pgvector + BM25) over *your* codebase and golden seeds
- A **fixed LangGraph workflow** (research → plan → write → pytest → bounded repair) that is **auditable** via checkpoints and explicit routing
- **LLM-agnostic** runs (swap `MODEL_PROVIDER`) and optional **on-prem** models — no dependency on a single vendor IDE
- An **ML risk gate** before expensive agent steps on large trees (see [Risk gate](#risk-gate))

**Not a fit** if you only need ad-hoc tests in the editor, or if you need **security scanning / dynamic attack** tooling — that is [roadmap interest only](docs/ROADMAP.md), not shipped today.

Future directions (community / ideas): [docs/ROADMAP.md](docs/ROADMAP.md).

## Bring your own repo (no bundled dataset)

This project **does not ship a target codebase, golden test seeds, or pre-built vector index**. Each user points **`REPO_PATH`** at **their own** repository (any Python project you want tests for), adds **golden pytest examples** under `seed_data/` (see below), runs **ingestion**, then runs the agent. Generated tests are written **inside that repo**. Embeddings and the BM25 corpus live in Postgres (`DATABASE_URL`), not in the git tree.

**Ingest is required** before meaningful researcher retrieval — see step 3 below. `main.py` and `run_local.py` warn if the vector store is empty when you start an agent-only run.

For a one-page cheat sheet, see [docs/QUICKSTART.md](docs/QUICKSTART.md).

## Hybrid retrieval (at a glance)

ARTS does **not** fuse BM25 and vectors into a single ranked list. **Ingest** builds two indexes; the **researcher agent** chooses tools (LLM-driven hybrid RAG):

| Tool | Index | Use for |
|------|--------|---------|
| `search_dependencies_bm25` | Postgres `bm25_chunks` (raw source text) | Exact dependency / `def` / `class` implementations |
| `search_source_code_semantic` | pgvector (LLM summaries on source) | Conceptual “what does this logic do?” in production code |
| `search_golden_tests_semantic` | pgvector (seed / test chunks, `is_test=True`) | How **your** repo mocks, fixtures, and patterns |

```mermaid
flowchart LR
  subgraph ingest [Ingest --both]
    Code[Source + seed chunks]
    Code --> Sum[LLM summary]
    Sum --> PG[(Postgres pgvector)]
    Code --> BM25[(bm25_chunks)]
  end
  subgraph tools [Researcher tools via MCP]
    T1[search_dependencies_bm25]
    T2[search_source_code_semantic]
    T3[search_golden_tests_semantic]
  end
  BM25 --> T1
  PG --> T2
  PG --> T3
```

Semantic hits return **description + `metadata.source_code`** (`VectorDBService.search_code`). Details, LangGraph flow, and production notes: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

## Quickstart

### 1. Clone and install

```bash
git clone https://github.com/jubranodesign/ARTS.git
cd ARTS
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -e .
# or: pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

- Copy from [`.env.example`](.env.example) any keys you are missing (merge; do not wipe existing secrets).
- Set **`REPO_PATH`** to the repository you want to test (required).
- Install **ARTS** (`pip install -e .`) to run the host CLI. Target-repo imports are resolved in the **sandbox** container, not in that venv — see [docs/TARGET_REPO.md](docs/TARGET_REPO.md).
- Set **`MODEL_PROVIDER`** (default `mistral`) and the matching API key (e.g. `MISTRAL_API_KEY`).
- **`REPO_LANGUAGE`** defaults to **`python`**. Ingest and the agent graph (paths, prompts) follow langchain **`Language`** ids (see `shared/repo_language.py`). **Python** uses built-in **pytest**; other languages require **`ARTS_TEST_RUNNER`** or `<REPO_PATH>/.arts/runner.py` — see [BYOR test runner](#byor-test-runner).
- Optionally set **`USER_TASK`** or pass `--task` (default matches the [demo task](#demo); see [Agent task](#agent-task-user_task)).

#### Golden seed data (your examples)

ARTS does **not** include reference tests for your target repo. Before **`ingest --both`**, add golden test files under **`seed_data/`** (or **`REPO_SEED_PATH`**) using the **same file extensions** as your `REPO_LANGUAGE` source (e.g. `.py`, `.ts`, `.java`).

Golden seeds show the researcher **how your project writes tests**: imports, mocks, fixtures, naming, and patterns (HTTP, DB context managers, `caplog`, etc.). They are indexed separately from production source and retrieved via **`search_golden_tests_semantic`**. Seed ingest stores **`test_status: passed`** on those chunks, the same label a file receives after the executor saves a passing test. The summarizer builds **`golden_test_summary`** only from a chunk with that status. Older seed chunks have no status and appear as **`N/A`**, so they are skipped.

- Keep seeds **representative** of the style you want generated.
- Cover the **kinds of complexity** you care about in target modules.
- Re-run **`python ingest.py --repo-path "%REPO_PATH%" --both`** after changing seed files. Each publish writes a private staging collection (`<live>__staging-<uuid>`). Search keeps the previous index until one swap, guarded by a Postgres advisory lock, publishes that batch. `mode=both` swaps pgvector and BM25 together and leaves rows under `tests/` in place. A seed-only, source-only, or single passing-test ingest swaps just that scope. Use **`VectorDBService.clear_db()`** only to wipe pgvector and `bm25_chunks` without re-running ingest.

Example layout in the repo under test:

```text
REPO_PATH/
  seed_data/
    test_example_patterns.py   # you provide — not shipped with ARTS
  analysis_service/
    analysis.py                  # example target from the demo task
```

Default seed path: `<REPO_PATH>/seed_data` (`shared/paths.get_repo_seed_path`). Override with **`REPO_SEED_PATH`** in `.env`.

### 3. Ingest (**required** — first time or after repo changes)

Start Postgres, then index **your** repo. **`--both`** ingests **seed/golden tests first**, then full **source** (pgvector, and BM25 on source only).

Host script (writes Postgres directly; `--repo-path` is for this CLI only):

```bash
docker compose up -d postgres
python ingest.py --repo-path "%REPO_PATH%" --both
```

Or call the RAG service. Do **not** send `repo_path` in the JSON body; the service uses its own `REPO_PATH` (in Compose, the mount at `/workspace/repo`):

```bash
docker compose up -d --build postgres rag
curl -X POST http://127.0.0.1:8002/ingest -H "Content-Type: application/json" -d "{\"mode\":\"both\"}"
```

`run_local.py` with `RUN = "both"` posts that same `/ingest` and then runs the agent. `POST /ingest` stays synchronous: it returns `200` only after seed and source have been saved.

How summaries, raw code, and BM25 relate: [Ingestion & retrieval storage](#ingestion--retrieval-storage).

### 4. Run the agent

The graph loads search and file tools from MCP and runs pytest through the sandbox service. Those processes must be up (Postgres, RAG, MCP RAG, Files, MCP Files, Sandbox):

```bash
docker compose up -d --build
python main.py --repo-path "%REPO_PATH%"
# default demo task (override with --task):
# --task "Write unit tests for the file analysis_service/analysis.py"
```

`main.py` runs the graph in-process and still passes the host `REPO_PATH` into the graph. HTTP calls to RAG, Files, Sandbox, and Graph do **not** send `repo_path`. Set `USE_GRAPH_HTTP=1` to post `POST /runs` on the graph container instead.

**Local dev (edit flags in file):**

```bash
python run_local.py
```

Set `LOG_LEVEL=DEBUG` in `.env` for detailed logs from `wait_for_task`, writer, and failure analysis.

### 5. What you should see

- Rich panels per graph node (researcher, designer, writer, executor).
- If the run **stops early** with little output, see [Risk gate](#risk-gate) below.

## Ingestion & retrieval storage

Ingestion uses a **dual-index** design: the same source chunks are stored differently for semantic vs keyword retrieval.

### pgvector (Postgres)

- Source and seed files are split into chunks, then **enriched with an LLM summary** using **language-agnostic ingest prompts** (`shared/ingestion_prompts.py`, wired via `shared/repo_language.py`).
- Chunk splitting and **file scanning** use **`REPO_LANGUAGE`** and matching suffixes via `get_ingest_allowed_extensions()` (**seed and source** share code extensions; source may also include `.md`).
- **Embeddings** are computed on **`page_content`** (the summary), not on raw syntax, and stored with LangChain **PGVector**.
- Embeddings are written to a **private staging collection** (`<live>__staging-<uuid>`) so concurrent publishes do not share rows. The swap into the live collection is one transaction and takes a Postgres advisory lock for that commit only. A scoped ingest swaps seed rows, source rows, or one `relative_path`. `mode=both` keeps the live index unchanged until seed and source are both in that private staging collection, then swaps pgvector and BM25 together. Embeddings whose path is under `tests/` stay, so a passed test indexed by the graph is not removed. Seed rows are stored with `metadata["test_status"]` = `passed`.
- The **original chunk** is kept in **`metadata["source_code"]`** and is returned with semantic search (`VectorDBService.search_code`).

### BM25 (`bm25_chunks`)

- Built only when ingesting **production source** (not seed-only runs).
- Indexes **raw source text** from each chunk (`utils/retrieval.prepare_bm25_documents`), excluding test/seed files. The replace is one Postgres transaction (`DELETE` then `INSERT`, commit when the block finishes).
- Tokenization follows **`REPO_LANGUAGE`** via `get_bm25_preprocess_func()` in `shared/repo_language.py`: **Python** splitter id → `python_code_tokenizer`; other known languages → `generic_code_tokenizer`.
- The Python tokenizer adds a `def_name` / `class_name` token only beside a real `def` or `class`. `POST /search/bm25` wraps a bare symbol as `def <name>` before ranking, so a definition outranks a call site. The route returns the first of the top 3 hits that is not the target file.
- The researcher reaches this through MCP `search_dependencies_bm25` → RAG HTTP.
- The RAG process caches `BM25Retriever` in memory. Each BM25 search compares `COUNT` / `MAX(id)` on `bm25_chunks` for the live collection, so ingest from another process (for example `python ingest.py` on the host) is picked up without restarting RAG. A lock lets only one thread rebuild that cache. Each search copies the retriever before setting `k`, so concurrent calls do not share that field. Ingest through `POST /ingest` in the same process still clears the cache directly.

### Researcher vs offline eval

| Consumer | Semantic (pgvector) | Keyword (BM25 / raw code) |
|----------|---------------------|---------------------------|
| Live agent (MCP → RAG HTTP) | Yes | Yes (BM25) |
| `python evaluation.py retrieval` | Yes | **No** — metrics match keywords against **`page_content` only** |

After changing `REPO_PATH` or target code, re-run ingest so pgvector and BM25 stay in sync.

### Agent task (`USER_TASK`)

Resolution order: CLI **`--task`** → **`USER_TASK`** in `.env` → `DEFAULT_USER_TASK` in `shared/constants.py`.

**Default (used in demos):**

```text
Write unit tests for the file analysis_service/analysis.py
```

Examples:

```bash
python main.py --repo-path "%REPO_PATH%" --task "Write unit tests for the file analysis_service/analysis.py"
```

```env
USER_TASK=Write unit tests for the file analysis_service/analysis.py
```

Use paths **relative to `REPO_PATH`**. Offline eval datasets under `evaluation/` may mention other modules (e.g. for BYOR tuning) — that is **separate** from the demo task above.

## Configuration reference

| Variable | Default | Purpose |
|----------|---------|---------|
| `REPO_PATH` | — | Target repo (required) |
| `REPO_LANGUAGE` | `python` | Langchain `Language` id: ingest, paths, agent prompts |
| `ARTS_TEST_RUNNER` | — | Optional `module:callable` for non-default test execution |
| `ARTS_METRICS_EXTRACTOR` | — | Optional `module:callable` for ML risk metrics (non-Python / custom) |
| `ARTS_TEST_FRAMEWORK` | — | Optional label in agent prompts (e.g. `jest`, `JUnit`) |
| `REPO_SEED_PATH` | `<REPO_PATH>/seed_data` | Golden tests for ingest (extensions match `REPO_LANGUAGE`) |
| `MODEL_PROVIDER` | `mistral` | Default LLM provider for graph nodes |
| `INGEST_MODEL_PROVIDER` | — | Ingest summaries (`CodeProcessor`); defaults to `MODEL_PROVIDER` |
| `*_MODEL_PROVIDER` | — | Optional per node: `RESEARCHER_`, `SUMMARIZER_`, `DESIGNER_`, `REVIEWER_`, `WRITER_` |
| `RISK_THRESHOLD` | `0.2` | Min ML risk score to enter researcher path |
| `MAX_TEST_ATTEMPTS` | `3` | Test failure → writer repair loops |
| `LOG_LEVEL` | `INFO` | Python logging (`DEBUG` for dev) |
| `USER_TASK` | `Write unit tests for the file analysis_service/analysis.py` | Demo default; override for your file |
| `DATABASE_URL` | `postgresql://arts:arts@localhost:5433/arts` | pgvector, BM25, and LangGraph checkpoints |
| `ARTS_SERVICE_TOKEN` | empty | Optional bearer for RAG, Files, Sandbox, MCP, and Graph HTTP. Empty skips checks |

### LangGraph `configurable` (per run)

Built by `shared/graph_config.build_langgraph_run_config`. **Not** the same as `.env` policy vars.

| Key | Required | Set via | Used by |
|-----|----------|---------|---------|
| `thread_id` | yes | `POST /runs`: auto `run-<uuid>` if omitted; in-process: `DEFAULT_THREAD_ID` / `GRAPH_CONFIG`. A second run with the same id gets HTTP 409 while the first still holds the Postgres advisory lock | Postgres checkpointer |
| `model_provider` | yes | `MODEL_PROVIDER` env / `GRAPH_CONFIG` | default for all LLM nodes |
| `model_providers` | no | `GRAPH_CONFIG` only | per-node map, e.g. `{"writer": "mistral", "researcher": "groq"}` |
| `repo_path` | yes | graph runner from `REPO_PATH` | in-process graph only |

HTTP clients do not send `repo_path`. Each service reads its own `REPO_PATH`. `vdb` and `processor` are not graph configurable keys.

**`GRAPH_CONFIG` / `configurable=`** may override: `thread_id`, `model_provider`, `model_providers`. Unknown keys raise `ValueError`.

Per-agent resolution: `model_providers[node_id]` → `{NODE}_MODEL_PROVIDER` env → `model_provider` → `MODEL_PROVIDER`. See `shared/agent_llm_policy.py`.

Example: `GRAPH_CONFIG = {"model_provider": "groq", "model_providers": {"writer": "mistral"}, "thread_id": "dev-1"}` in `run_local.py`.

**Env-only policy** (not in `configurable`): `RISK_THRESHOLD`, `MAX_TEST_ATTEMPTS` — see `shared/run_policy.py`.

Single source for merge/validation: `shared/graph_config.py`. Defaults for provider/thread: `shared/run_policy.py` + `DEFAULT_THREAD_ID` in graph_config.

**Vector DB:** the graph does not hold a `VectorDBService`. Search goes MCP → RAG HTTP. `run_ingest_only` posts `POST /ingest`. The `ingest.py` CLI and offline eval construct `VectorDBService()` against `DATABASE_URL`.

## Risk gate

After `wait_for_task`, a random-forest risk score is computed on the target file using **JM1-aligned static metrics** (see `ml_predictor/` — trained on NASA JM1 features, computed at runtime via **Radon** for Python or your **BYOR extractor**).

- If **`risk_score >= RISK_THRESHOLD`** (default **0.2**): flow continues to **researcher** → designer → writer → executor.
- If **`risk_score < RISK_THRESHOLD`**: the graph routes to **END**. You will **not** get tests or writer output — only the early risk step runs (plus stream setup). This is intentional (high-recall gate from the ML notebook), not a crash.

To proceed on “low risk” files during experiments, temporarily lower `RISK_THRESHOLD` in `.env` (e.g. `0.0`) or point `USER_TASK` at a file the model scores higher.

**Python (default):** metrics from Radon (`extract_code_metrics_radon` in `ml_predictor/utils.py`).

**Other languages:** provide metrics that return the same columns: `loc`, `v(g)`, `v`, `d`, `e`, `complexity_density`, `volume_per_line` — via **`ARTS_METRICS_EXTRACTOR`** or **`<REPO_PATH>/.arts/metrics.py`**. If extraction fails, risk defaults to **1.0** (researcher path). Template: [`docs/examples/arts_metrics.py`](docs/examples/arts_metrics.py).

## BYOR test runner

Python repos use **pytest** by default (`utils/testing.run_pytest`). Other languages (or custom Python flows) need a **bring-your-own runner**:

1. **`ARTS_TEST_RUNNER=package.module:run_tests`** — callable on `PYTHONPATH` (add `REPO_PATH` or install your package).
2. **`<REPO_PATH>/.arts/runner.py`** — define `run_tests(full_test_path, repo_path, env=None, timeout=60) -> (status, logs)`.

Example template: [`docs/examples/arts_runner.py`](docs/examples/arts_runner.py). You install repo dependencies and implement the command (Jest, `mvn test`, etc.) inside the runner.

## Limitations

Read these before running on an important repository.

### Demo validation scope

Documented demos and the default **`USER_TASK`** above were **not** stress-tested on complicated cases (multi-service repos, async/concurrency, full error matrices, security-sensitive code). Treat output as a **starting point** for human review.

### Multi-language BYOR

**`REPO_LANGUAGE`** drives ingest, task path parsing, test output paths, and generic agent prompts. **Mono-repo / mono-language** is assumed (one splitter id for all indexed files). **Polyglot** repos (mixed languages under one `REPO_LANGUAGE`) are not supported. The ML **risk gate** uses Radon on **Python** by default; other languages need a **BYOR metrics extractor** (same JM1 feature columns) for calibrated scores — otherwise risk falls back to **1.0**.

Repair-loop hints (`failure_analyzer`) and logging rules remain **Python-oriented**; quality on non-Python repos depends on golden seeds and your runner logs.

### Graph interrupt (`wait_for_task`)

The compiled graph uses `interrupt_before=["wait_for_task"]` for LangGraph Studio / human-in-the-loop workflows. The CLI and `run_local` path **seed state** with `update_state` and then **`stream`**, which resumes past the interrupt. If you invoke the graph differently (e.g. raw LangGraph CLI without that pattern), `wait_for_task` may not run until you resume correctly.

### Ingestion required

Semantic and BM25 tools expect rows in Postgres (pgvector collection plus `bm25_chunks` after a source ingest). Run **`ingest.py --both`**, **`POST /ingest`**, or `RUN=both` in `run_local.py` before expecting useful researcher retrieval. See [Ingestion & retrieval storage](#ingestion--retrieval-storage).

### ML model at import

`wait_for_task` imports `ml_predictor` and loads the sklearn model when that node module loads. First run can be slower; the model file must be present in the project layout expected by `ml_predictor.utils`.

### Writes and test execution under `REPO_PATH`

The writer uses MCP file tools to **read and write files under the Files service `REPO_PATH`**, typically under `tests/…`. The executor posts the test to **Sandbox HTTP** (`SANDBOX_BASE_URL`), which runs pytest or your **BYOR runner** in that service. Use a disposable clone or branch. See [docs/TARGET_REPO.md](docs/TARGET_REPO.md) and [docs/SANDBOX.md](docs/SANDBOX.md).

### Checkpoints (Postgres)

Runs persist LangGraph state in Postgres (`DATABASE_URL`), same database as the vector store. Re-use the same `thread_id` to continue a thread. Checkpoints support **audit and resume** — they do **not** automatically revert failed test-repair attempts to an earlier graph state (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) § Test repair loop).

## Project layout (short)

| Path | Role |
|------|------|
| `docs/QUICKSTART.md` | Condensed setup |
| `docs/ARCHITECTURE.md` | LangGraph flow, hybrid retrieval, multi-vector ingest |
| `docs/TARGET_REPO.md` | BYOR dependencies, seeds, local vs isolated runtime |
| `docs/ROADMAP.md` | Future ideas (not implemented): security plugin, per-job clone teardown, eval alignment |
| `docs/RAG.md` | RAG HTTP (ingest and search) |
| `docs/MCP.md` | Researcher tools over MCP SSE |
| `docs/FILES.md` | Read / write / patch over Files HTTP and MCP |
| `docs/SANDBOX.md` | Pytest HTTP used by the executor |
| `docs/WORKFLOW.md` | Cloud Workflow that runs the graph and opens a GitHub PR |
| `main.py` | CLI + streaming UX |
| `run_local.py` | Dev entry (`RUN=ingest\|agent\|both`) |
| `ingest.py` | Host ingest into Postgres (pgvector + BM25) |
| `graph/builder.py` | LangGraph definition; loads MCP tools |
| `graph/routes.py` | Risk gate, repair loop |
| `agents/` | Researcher, designer, writer, executor nodes |
| `evaluation/` | Offline RAG/metrics (not imported by the live graph) |

## Development notes

- Entry points call `configure_logging()` after `load_dotenv()`. `build_app()` does **not** change log level, so `LOG_LEVEL=DEBUG` stays active for the whole run.
- Do not commit `.env` (see `.gitignore`). Index data lives in the Postgres volume, not in the repo.

For deeper evaluation workflows, see below. **Ground truth** for Ragas lives in evaluation datasets, not in `main.py` or `GRAPH_CONFIG`.

## Offline evaluation

Evaluations are **separate from the agent graph**. They help you check retrieval quality and a bundled researcher RAG sample after you **ingest your own repo**.

1. Set `REPO_PATH` and run ingest (datasets in `evaluation/retrieval/datasets.py` target scraper-style queries — edit them for your codebase).

**Retrieval eval vs live retrieval:** `python evaluation.py retrieval` only queries **pgvector** (semantic search on LLM **summaries** in `page_content`). It does **not** use the BM25 index or match against raw code in `metadata["source_code"]`. The bundled dataset uses literal code-style keywords — for your repo, prefer phrases that appear in summaries, or extend `evaluation/retrieval/metrics.py` to check `source_code` as well. See [Ingestion & retrieval storage](#ingestion--retrieval-storage).

2. **Retrieval** (pgvector summary metrics):

```bash
python evaluation.py retrieval
```

3. **RAG / Ragas** (optional extra; uses static sample in `evaluation/rag/researcher_agent/datasets.py`):

```bash
pip install -e ".[eval]"
python evaluation.py rag
# or: python -m evaluation rag
```

**Without CLI** — edit `run_eval_local.py` (`RUN = "retrieval"` | `"rag"`) or import:

```python
from evaluation import run_retrieval_eval, run_rag_eval
run_retrieval_eval(vdb)  # pass shared VectorDBService after ingest
run_rag_eval()
```

Requires LLM + embedding API keys (same as the agent). For a different project, update the dataset files under `evaluation/retrieval/` and `evaluation/rag/`.
