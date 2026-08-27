"""
Phase 4 — Week 15 D4-D5: Load / scale test.

Hits /confidence/api/confidence/{sku} N times concurrently and reports
latency percentiles. The ImplementationPlan calls for cache reads staying
<100ms p95 at 10x current traffic (EORS sale scenario).

Usage:
  python scale_test.py                    # 1000 requests, 32 workers
  python scale_test.py 5000 64            # 5000 requests, 64 workers
"""
import concurrent.futures
import random
import sys
import time
import urllib.request

from mock_catalog import CATALOG

BASE = "http://127.0.0.1:8744"
SKUS = [s["sku"] for s in CATALOG]


def one_request(_):
    sku = random.choice(SKUS)
    t0 = time.time()
    try:
        with urllib.request.urlopen(f"{BASE}/confidence/api/confidence/{sku}", timeout=5) as r:
            r.read()
        return (time.time() - t0) * 1000, True
    except Exception as e:
        return (time.time() - t0) * 1000, False


def pct(sorted_samples, p):
    idx = min(len(sorted_samples) - 1, int(len(sorted_samples) * p / 100))
    return round(sorted_samples[idx], 2)


def run(n=1000, workers=32):
    print(f"Firing {n} requests with {workers} concurrent workers at {BASE}/confidence/api/confidence/*")
    start = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(one_request, range(n)))
    wall = time.time() - start

    latencies = [r[0] for r in results if r[1]]
    errors = sum(1 for r in results if not r[1])
    latencies.sort()

    if not latencies:
        print("All requests failed.")
        return

    print(f"\nTotal wall time: {wall:.2f}s  ({n/wall:.1f} req/s)")
    print(f"Successful: {len(latencies)}  Errors: {errors}")
    print(f"Latency (ms):  p50={pct(latencies, 50)}  p95={pct(latencies, 95)}  p99={pct(latencies, 99)}  max={round(latencies[-1], 2)}")
    p95 = pct(latencies, 95)
    target = 100
    verdict = "PASS" if p95 <= target else "FAIL"
    print(f"\nPhase 4 p95 target: {target}ms  ->  actual p95: {p95}ms  ->  {verdict}")
    if verdict == "FAIL":
        print("Note: this is a single-process Python HTTPServer with SQLite. Production target")
        print("assumes a properly cache-fronted stack (Redis/Memcached + horizontally-scaled API).")


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    w = int(sys.argv[2]) if len(sys.argv) > 2 else 32
    run(n, w)
