# ARTS architecture

High-level design for the **Agentic Repo Test System**. For setup, see [README](../README.md) and [QUICKSTART](QUICKSTART.md). For target-repo dependencies, see [TARGET_REPO](TARGET_REPO.md).

## End-to-end pipeline

ARTS runs on your machine against **`REPO_PATH`** (bring your own repo). Typical flow:

1. **Ingest** (`ingest.py --both` or `POST /ingest`) — index golden seeds + source into Postgres pgvector; build BM25 on source in `bm25_chunks`.
2. **Configure** — `.env`: `REPO_PATH`, `DATABASE_URL`, API keys, optional `USER_TASK`. Start Postgres, RAG, MCP, Files, and Sandbox before an agent run.
3. **Agent** (`main.py` / `run_local.py`) — LangGraph stream: risk gate → research (MCP) → design → write (MCP files) → sandbox pytest → optional repair loop.

```mermaid
flowchart TD
  subgraph setup [Setup]
    Ing[ingest --both]
    Dep[pip install target repo deps]
    Ing --> Dep
  end
  setup --> WFT[wait_for_task]
  WFT --> Risk{ML risk >= threshold?}
  Risk -->|no| EndLow[END]
  Risk -->|yes| Res[researcher]
  Res -->|tool calls| RT[researcher_tools]
  RT --> Res
  Res --> Sum[summarizer]
  Sum --> Des[designer]
  Des -->|tools| DT[designer_tools]
  DT --> Des
  Des --> FCD[final_cleaner_designer]
  FCD --> Route{review done?}
  Route -->|no| Rev[reviewer]
  Rev -->|tools| RvT[reviewer_tools]
  RvT --> Rev
  Rev --> FCD
  Route -->|yes| Wri[writer]
  Wri -->|tools| WT[writer_tools]
  WT --> Wri
  Wri --> FCW[final_cleaner_writer]
  FCW --> Ex[executor: pytest]
  Ex --> Test{passed?}
  Test -->|yes| Save[save_successful_test]
  Save --> EndOK[END]
  Test -->|no, attempts left| Wri
  Test -->|no, max attempts| EndFail[END]
```

Graph definition: `graph/builder.py`. Routing (risk gate, repair loop): `graph/routes.py`.

### Risk gate

After `wait_for_task`, a random-forest model scores the **target file** (Python metrics via Radon). If **`risk_score < RISK_THRESHOLD`** (default `0.2`), the graph ends — no researcher, writer, or tests. Lower the threshold for experiments (`RISK_THRESHOLD=0.0` in `.env`).

### Test repair loop (self-healing)

On pytest failure:

1. **`executor`** captures stdout/stderr and increments **`attempts`**.
2. If **`attempts < MAX_TEST_ATTEMPTS`**, the graph routes to **`writer`** with logs; **`failure_analyzer`** picks a repair prompt.
3. That repair turn can call **`read_local_file`** and **`patch_test_code`** only (SEARCH/REPLACE blocks, or a `*** Begin Patch` hunk, via `utils/patch.py`). It cannot overwrite the file with **`write_local_file`**. The executor then runs the test with `install: true`.
4. If max attempts is reached, the graph **stops** (no further writer loop).

**Checkpoints** live in Postgres (`DATABASE_URL`, LangGraph tables created by `AsyncPostgresSaver.setup()`). They record graph state for **resume and inspection** (`get_state_history` in `main.py`). There is **no automatic rollback** to a prior checkpoint or git state when repairs fail; use version control on `REPO_PATH` for file-level recovery.

---

## Hybrid retrieval

“Hybrid” here means **two indexes at ingest** plus **three researcher tools** at runtime — not a single fused retrieval score.

### Ingest: dual index (multi-vector)

| Store | Built from | Used for |
|-------|------------|----------|
| **pgvector** (LangChain PGVector collection) | LLM **summaries** embedded in `page_content`; raw chunk in `metadata.source_code` | Semantic search (source + seeds) |
| **BM25** (Postgres `bm25_chunks`) | **Raw** source code chunks (non-test files) | Keyword / symbol-style dependency lookup |

Seed ingest (`--both` first pass) uses test-oriented summaries. For `mode=both`, seed and source are written to a private staging collection; search keeps the live index until one locked swap publishes pgvector and BM25 together. Rows under `tests/` stay in the live collection. A single-scope ingest uses its own staging collection and swaps only that scope (by `is_test`, or by `relative_path` for one passing test). See README § [Ingestion & retrieval storage](../README.md#ingestion--retrieval-storage).

```mermaid
flowchart TB
  subgraph source_ingest [Source ingest]
    Scan[CodeScanner]
    Split[CodeProcessor splitter]
    LLM[LLM chunk summary]
    Scan --> Split --> LLM
    LLM --> PgStage[staging collection]
    PgStage --> PgSwap[swap into live collection]
    Split --> Meta[metadata.source_code]
    Meta --> PgStage
    Meta --> BM25Build[BM25 staged with the swap]
  end
```

Implementation: `services/code_processor.py`, `ingest.py`, `services/vector_db_service.py`, `utils/retrieval.prepare_bm25_documents`. `POST /ingest` is a synchronous FastAPI route: it holds one worker thread until the save finishes and returns `200` only then. Search routes stay async, so a search during ingest is not queued behind that thread.

### Runtime: researcher tools

The graph loads tools from MCP (`graph/mcp_tools.py`): RAG SSE for search, Files SSE for read/write/patch. The researcher LLM follows `agents/researcher_agent/prompts.py`:

1. **`search_dependencies_bm25`** — MCP → `POST /search/bm25`. A bare symbol is wrapped as `def <name>` and ranked as `def_name` / `class_name`. The Python tokenizer emits that token only beside a definition, so a definition outranks a call site. The route skips the target file and returns the first of the top 3 remaining hits (**raw code**). It does not guarantee the hit is the only definition in the repo.
2. **`search_source_code_semantic`** — MCP → `POST /search/source` (`is_test=False`); returns description + source snippets.
3. **`search_golden_tests_semantic`** — MCP → `POST /search/golden-tests` (`is_test=True`); golden / seed patterns for the writer and designer.

The agent loops **researcher ↔ researcher_tools** until it finishes tool discovery, then **summarizer** copies the research dump into state and sets **`golden_test_summary`** from one chunk whose `STATUS` is `passed`. Seed ingest writes that status; a chunk with `N/A` is not used. Which symbols get a BM25 call, and how semantic queries are phrased, is the model's choice. The prompt asks for `def` / `class` and for a separate query when the file has both API and database patterns; it does not force every import.

### Offline eval vs live agent

| | Live researcher | `evaluation.py retrieval` |
|--|-----------------|---------------------------|
| pgvector semantic | Yes | Yes |
| BM25 | Yes | **No** |
| Keyword check | N/A | On `page_content` (summaries) only |

---

## Agents (downstream of research)

| Node | Role |
|------|------|
| **designer** | Test plan from research dump + golden examples |
| **reviewer** | Critique plan; loop until review completes |
| **writer** | First turn: `read_local_file` and `write_local_file`. After pytest fails: `read_local_file` and `patch_test_code` |
| **executor** | `POST` sandbox `/run` → pytest or BYOR runner |
| **save_successful_test** | `POST /ingest/test-file` on RAG (one file, after the test passes). Snapshot mode copies that file from Files first |

Cloud Workflow `arts-graph-flow` calls `POST /runs`, then opens a GitHub pull request only when the test passed. See [WORKFLOW.md](WORKFLOW.md).

Prompts assume **pytest** and Python syntax today (`REPO_LANGUAGE=python` only).

---

## Configuration surfaces

| Layer | Examples |
|-------|----------|
| `.env` | `REPO_PATH`, `DATABASE_URL`, `RISK_THRESHOLD`, `MAX_TEST_ATTEMPTS`, `REPO_LANGUAGE`, `USER_TASK`, optional `ARTS_SERVICE_TOKEN` |
| LangGraph `configurable` | `repo_path`, `model_provider`, `model_providers`, `thread_id` |
| HTTP services | RAG, Files, Sandbox, and Graph read **their** `REPO_PATH`. Clients do not send `repo_path` |

`ARTS_SERVICE_TOKEN` empty means local Compose does not check auth. When it is set, RAG, Files, Sandbox, Graph, and both MCP servers require `Authorization: Bearer` on every route except `GET /health`. On private Cloud Run, callers send a Google ID token when the target URL is `https://`, and `ARTS_SERVICE_TOKEN` stays empty because Cloud Run already uses `Authorization`.

---

## Services and a long ingest

| Piece | Behavior |
|-------|----------|
| `POST /ingest` | Synchronous. One thread until seed (then source, for `both`) is committed. Search stays on the event loop. |
| `POST /runs` | Async graph run. The HTTP call waits until the agent finishes. Omit `thread_id` to get a new `run-<uuid>` per request. The same `thread_id` while a run is in progress returns 409. A queue (Cloud Tasks) is not wired up. |
| Search during ingest | Sees the last committed batch. It does not see an uncommitted BM25 replace. After the seed commit and before the source commit, semantic search can see new seed rows beside the previous source rows. |
| Locks | Ingest swap and an in-flight graph `thread_id` each take a Postgres advisory lock. There is no lock on the repo directory. |

A periodic Cloud Scheduler call can use the same `POST /ingest` and wait for `200`. That is configuration (timeout, secrets, token), after a second ingest on a long-lived RAG process succeeds. Re-ingest on the same process can still fail with `Collection not found`; restart the RAG process or replace the collection before relying on a schedule.

---

## Production direction

The executor already calls **Sandbox HTTP** ([SANDBOX.md](SANDBOX.md)): pytest runs in that container against the mounted `REPO_PATH`, not in the graph process. The container does **not** clone a fresh repo per job or tear the environment down afterward.

Cloud deploy of the current HTTP services is the same env contract (Postgres, `ARTS_SERVICE_TOKEN`, API keys in Secret Manager). See [RAG.md](RAG.md).

Community ideas (security plugin, per-job isolation, eval alignment): [ROADMAP.md](ROADMAP.md).
