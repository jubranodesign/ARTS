"""One-off pre-cloud manual checks (ingest/search sequence). Delete when done."""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8002"
GRAPH = "http://127.0.0.1:8007"


def get(path: str) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=60) as r:
        return json.loads(r.read())


def post(path: str, body: dict, *, timeout: float = 600) -> tuple[dict, int]:
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        BASE + path,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read()), r.status
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode() or "{}"), e.code


def step2_reingest_bm25() -> int:
    print("=== health (before) ===", get("/health"), flush=True)
    print("=== ingest source #1 ===", flush=True)
    t0 = time.time()
    body, st = post("/ingest", {"mode": "source"})
    print(st, body, f"elapsed={time.time() - t0:.0f}s", flush=True)
    if st != 200 or not body.get("ok"):
        return 1
    s1, st = post("/search/bm25", {"query": "scraper"}, timeout=120)
    print("=== search bm25 #1 ===", st, "hits", len(s1.get("hits", [])), flush=True)
    print("=== health (mid) ===", get("/health"), flush=True)
    print("=== ingest source #2 ===", flush=True)
    t0 = time.time()
    body2, st2 = post("/ingest", {"mode": "source"})
    print(st2, body2, f"elapsed={time.time() - t0:.0f}s", flush=True)
    if st2 != 200 or not body2.get("ok"):
        return 1
    s2, st = post("/search/bm25", {"query": "scraper"}, timeout=120)
    print("=== search bm25 #2 ===", st, "hits", len(s2.get("hits", [])), flush=True)
    print("=== health (after) ===", get("/health"), flush=True)
    return 0


TEST_FILE = "tests/scraper_service/test_scraper.py"


def _count_tests_in_pg() -> int:
    import subprocess

    sql = (
        "SELECT COUNT(*) FROM langchain_pg_embedding e "
        "JOIN langchain_pg_collection c ON e.collection_id = c.uuid "
        "WHERE c.name = 'codebase_index' "
        "AND e.cmetadata::text LIKE '%tests/%';"
    )
    out = subprocess.check_output(
        ["docker", "exec", "arts-postgres", "psql", "-U", "arts", "-d", "arts", "-t", "-c", sql],
        text=True,
    )
    return int(out.strip())


def step3_keep_tests() -> int:
    tests_before = _count_tests_in_pg()
    print("=== tests/ rows (before) ===", tests_before, flush=True)
    print("=== health (before) ===", get("/health"), flush=True)
    body, st = post("/ingest/test-file", {"file_path": TEST_FILE}, timeout=600)
    print("=== ingest test-file ===", st, body, flush=True)
    if st != 200 or not body.get("ok"):
        return 1
    tests_mid = _count_tests_in_pg()
    print("=== tests/ rows (after test-file) ===", tests_mid, flush=True)
    print("=== ingest both ===", flush=True)
    t0 = time.time()
    body2, st2 = post("/ingest", {"mode": "both"}, timeout=600)
    print(st2, body2, f"elapsed={time.time() - t0:.0f}s", flush=True)
    if st2 != 200 or not body2.get("ok"):
        return 1
    tests_after = _count_tests_in_pg()
    print("=== tests/ rows (after both) ===", tests_after, flush=True)
    print("=== health (after) ===", get("/health"), flush=True)
    if tests_after < tests_mid or tests_after == 0:
        print("FAIL: tests/ embeddings were not kept", flush=True)
        return 1
    print("PASS: tests/ embeddings kept", flush=True)
    return 0


def _post_url(base: str, path: str, body: dict, *, timeout: float = 600) -> tuple[dict, int]:
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        base + path,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read()), r.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode() or "{}"
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"detail": raw}
        return payload, e.code


def step4_thread_409() -> int:
    thread_id = "precloud-concurrent-lock-test"
    task = "Generate pytest tests for the scraper service."
    body = {"user_task": task, "thread_id": thread_id}
    first: list[tuple[dict, int]] = []

    def start_first():
        try:
            first.append(_post_url(GRAPH, "/runs", body, timeout=900))
        except Exception as exc:  # noqa: BLE001
            first.append(({"error": str(exc)}, 0))

    print("=== POST /runs #1 (background) ===", flush=True)
    t = threading.Thread(target=start_first, daemon=True)
    t.start()
    time.sleep(4)
    print("=== POST /runs #2 (same thread_id) ===", flush=True)
    second, st2 = _post_url(GRAPH, "/runs", body, timeout=60)
    print("second status:", st2, second, flush=True)
    if st2 != 409:
        print("FAIL: expected 409 on concurrent run", flush=True)
        return 1
    detail = str(second.get("detail", second))
    if "already running" not in detail.lower():
        print("FAIL: unexpected 409 body", flush=True)
        return 1
    print("PASS: 409 thread busy (first run may still be running in background)", flush=True)
    return 0


def step5_parallel_ingest() -> int:
    body = {"mode": "seed"}
    outcomes: list[tuple[dict, int]] = []

    def one():
        try:
            outcomes.append(post("/ingest", body, timeout=600))
        except Exception as exc:  # noqa: BLE001
            outcomes.append(({"error": str(exc)}, 0))

    print("=== parallel ingest seed x2 ===", flush=True)
    threads = [threading.Thread(target=one) for _ in range(2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    codes = [c for _, c in outcomes]
    print("status codes:", codes, flush=True)
    if len(outcomes) != 2:
        return 1
    if not all(c == 200 for _, c in outcomes):
        print("NOTE: not both 200 — check logs if one failed by design", flush=True)
    # Either both succeed with separate staging, or one 500 — index must stay healthy
    h = get("/health")
    print("health after:", h, flush=True)
    if h.get("embeddings", 0) == 0:
        print("FAIL: empty index", flush=True)
        return 1
    print("PASS: index still populated after parallel ingest", flush=True)
    return 0


def step6_parallel_bm25() -> int:
    print("=== parallel BM25 x4 ===", flush=True)

    def one(k_query: str):
        return post("/search/bm25", {"query": k_query}, timeout=120)

    queries = ["scraper", "fetch", "parse", "client"]
    results: list[tuple[dict, int]] = []

    def worker(q: str):
        results.append(one(q))

    threads = [threading.Thread(target=worker, args=(q,)) for q in queries]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    if any(st != 200 for _, st in results):
        print("FAIL:", results, flush=True)
        return 1
    print("PASS: all", len(results), "BM25 calls 200", flush=True)
    return 0


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "step2"
    if name == "step2":
        raise SystemExit(step2_reingest_bm25())
    if name == "step3":
        raise SystemExit(step3_keep_tests())
    if name == "step4":
        raise SystemExit(step4_thread_409())
    if name == "step5":
        raise SystemExit(step5_parallel_ingest())
    if name == "step6":
        raise SystemExit(step6_parallel_bm25())
    raise SystemExit(f"unknown step {name!r}")