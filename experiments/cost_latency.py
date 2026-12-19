"""Direction B: verifier latency per check vs judge tokens per check (no model calls)."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from certify import build, load

from nyaya_verify.core.verifier import Verifier

ROOT = Path(__file__).parents[1]
specs = load(ROOT / "templates" / "test")[:40]
n, tot = 0, 0.0
for s in specs:
    pack, items, _ = build(s, 5, 6, 3)
    v = Verifier(pack)
    t = time.perf_counter()
    for it in items:
        v.verify(it.case, it.argument)
    tot += time.perf_counter() - t
    n += len(items)
b = [(ROOT / "results/round3" / f"batch_{i}.txt").read_text() for i in range(4)]
chars = sum(map(len, b)); items = 80
tok_in = chars / 4 / items          # rough: 4 chars per token
out_tok = sum(len(json.loads(p.read_text()[p.read_text().find('['):p.read_text().rfind(']')+1])) for p in (ROOT / "results/round3").glob("out_[0-3].json")) * 25 / items
print(f"verifier: {n} checks in {tot:.2f}s = {tot / n * 1000:.2f} ms/check, {n / tot:.0f} checks/s, one CPU core, no model")
print(f"judge (batched 20 per call): about {tok_in:.0f} input and {out_tok:.0f} output tokens per check (rough 4 chars/token)")
print(f"per 1M alerts: verifier {tot / n * 1e6 / 3600:.2f} CPU-hours; judge {tok_in * 1e6 / 1e9:.2f}B input tokens, {out_tok * 1e6 / 1e9:.3f}B output tokens")
