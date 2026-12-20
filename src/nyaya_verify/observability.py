"""Dependency-free metrics (Prometheus text format) and structured logging."""
from __future__ import annotations

import json
import logging
import threading
from collections import defaultdict

log = logging.getLogger("nyaya")
_BUCKETS = (1, 5, 10, 25, 50, 100, 250, 1000)


class Metrics:
    def __init__(self):
        self._lock = threading.Lock()
        self.verdicts: dict[tuple[str, str], int] = defaultdict(int)
        self.faults: dict[tuple[str, str], int] = defaultdict(int)
        self.errors: dict[str, int] = defaultdict(int)
        self.latency: dict[str, list[int]] = defaultdict(lambda: [0] * (len(_BUCKETS) + 1))
        self.latency_sum: dict[str, float] = defaultdict(float)

    def observe(self, domain: str, trace, ms: float) -> None:
        with self._lock:
            self.verdicts[(domain, trace.verdict)] += 1
            for c in trace.fault_classes:
                self.faults[(domain, c)] += 1
            idx = next((i for i, b in enumerate(_BUCKETS) if ms <= b), len(_BUCKETS))
            self.latency[domain][idx] += 1
            self.latency_sum[domain] += ms

    def error(self, kind: str) -> None:
        with self._lock:
            self.errors[kind] += 1

    def render(self) -> str:
        L = ["# TYPE nyaya_verifications_total counter"]
        for (d, v), n in sorted(self.verdicts.items()):
            L.append(f'nyaya_verifications_total{{domain="{d}",verdict="{v}"}} {n}')
        L.append("# TYPE nyaya_faults_total counter")
        for (d, c), n in sorted(self.faults.items()):
            L.append(f'nyaya_faults_total{{domain="{d}",hetvabhasa="{c}"}} {n}')
        L.append("# TYPE nyaya_errors_total counter")
        for k, n in sorted(self.errors.items()):
            L.append(f'nyaya_errors_total{{kind="{k}"}} {n}')
        L.append("# TYPE nyaya_verify_latency_ms histogram")
        for d, counts in sorted(self.latency.items()):
            cum = 0
            for b, n in zip(list(_BUCKETS) + ["+Inf"], counts):
                cum += n
                L.append(f'nyaya_verify_latency_ms_bucket{{domain="{d}",le="{b}"}} {cum}')
            L.append(f'nyaya_verify_latency_ms_sum{{domain="{d}"}} {self.latency_sum[d]:.3f}')
            L.append(f'nyaya_verify_latency_ms_count{{domain="{d}"}} {cum}')
        return "\n".join(L) + "\n"


def log_event(**kv) -> None:
    log.info(json.dumps(kv, default=str, sort_keys=True))
