"""Throughput/latency of the SDK and the REST service. python scripts/bench_platform.py [n] [out.md]"""
import json
import statistics
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from nyaya_verify.audit import AuditLog  # noqa: E402
from nyaya_verify.sdk import Nyaya  # noqa: E402
from nyaya_verify.server import make_app  # noqa: E402
from tests.helpers import make  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
out = sys.argv[2] if len(sys.argv) > 2 else None
items = [(d, *make(d, s)) for d in ("screening", "aml", "fraud") for s in range(1, 6)]
pct = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(len(xs) * p))]  # noqa: E731
rows = []

n = Nyaya()
lat = []
t0 = time.perf_counter()
for i in range(N):
    d, c, g = items[i % len(items)]
    t = time.perf_counter()
    n.verify_argument(d, c, g)
    lat.append((time.perf_counter() - t) * 1000)
el = time.perf_counter() - t0
rows.append(("SDK in-process, no audit", N / el, statistics.median(lat), pct(lat, .99)))

n2 = Nyaya(audit=AuditLog("/tmp/bench-audit.jsonl", key="k"))
Path("/tmp/bench-audit.jsonl").unlink(missing_ok=True)
n2 = Nyaya(audit=AuditLog("/tmp/bench-audit.jsonl", key="k"))
lat = []
t0 = time.perf_counter()
for i in range(N):
    d, c, g = items[i % len(items)]
    t = time.perf_counter()
    n2.verify_argument(d, c, g)
    lat.append((time.perf_counter() - t) * 1000)
el = time.perf_counter() - t0
rows.append(("SDK + signed audit log (file)", N / el, statistics.median(lat), pct(lat, .99)))

srv = make_app(Nyaya(), port=0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}/v1/verify/"
bodies = [(d, json.dumps({"case": c.model_dump(mode="json"), "output": g.model_dump(mode="json"),
                          "adapter": "json"}).encode()) for d, c, g in items]


def hit(i):
    d, b = bodies[i % len(bodies)]
    t = time.perf_counter()
    urllib.request.urlopen(urllib.request.Request(url + d, data=b)).read()
    return (time.perf_counter() - t) * 1000


M = max(200, N // 4)
for conc in (1, 8):
    t0 = time.perf_counter()
    with ThreadPoolExecutor(conc) as ex:
        lat = list(ex.map(hit, range(M)))
    el = time.perf_counter() - t0
    rows.append((f"REST /v1/verify, {conc} client(s)", M / el, statistics.median(lat), pct(lat, .99)))

md = "| path | verifications/s | p50 ms | p99 ms |\n|---|---|---|---|\n" + "\n".join(
    f"| {n_} | {r:,.0f} | {p50:.2f} | {p99:.2f} |" for n_, r, p50, p99 in rows)
print(md)
if out:
    Path(out).write_text(md + "\n")
