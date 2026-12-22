"""Thread-safe metrics collector with JSON and Prometheus exposition."""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from typing import Any


class MetricsCollector:
    """In-process counters for allow/deny decisions, latency, and throttled keys."""

    def __init__(self, *, top_n: int = 10) -> None:
        self._top_n = top_n
        self._lock = threading.Lock()
        self._allowed: dict[tuple[str, str], int] = defaultdict(int)
        self._denied: dict[tuple[str, str], int] = defaultdict(int)
        self._throttled_keys: dict[str, int] = defaultdict(int)
        self._latency_count = 0
        self._latency_sum_ms = 0.0
        self._latency_max_ms = 0.0
        self._started_at = time.time()

    def record(
        self,
        *,
        allowed: bool,
        policy_id: str,
        algorithm: str,
        subject: str,
        latency_ms: float,
    ) -> None:
        with self._lock:
            bucket = (policy_id, algorithm)
            if allowed:
                self._allowed[bucket] += 1
            else:
                self._denied[bucket] += 1
                self._throttled_keys[subject] += 1
            self._latency_count += 1
            self._latency_sum_ms += latency_ms
            if latency_ms > self._latency_max_ms:
                self._latency_max_ms = latency_ms

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            allowed_total = sum(self._allowed.values())
            denied_total = sum(self._denied.values())
            by_policy: dict[str, dict[str, Any]] = {}
            keys = set(self._allowed) | set(self._denied)
            for policy_id, algorithm in keys:
                entry = by_policy.setdefault(
                    policy_id,
                    {"algorithm": algorithm, "allowed": 0, "denied": 0},
                )
                entry["allowed"] += self._allowed[(policy_id, algorithm)]
                entry["denied"] += self._denied[(policy_id, algorithm)]
                entry["algorithm"] = algorithm

            top = sorted(
                self._throttled_keys.items(),
                key=lambda item: (-item[1], item[0]),
            )[: self._top_n]
            avg = (
                self._latency_sum_ms / self._latency_count if self._latency_count else 0.0
            )
            return {
                "uptime_seconds": max(0.0, time.time() - self._started_at),
                "allowed_total": allowed_total,
                "denied_total": denied_total,
                "checks_total": allowed_total + denied_total,
                "by_policy": by_policy,
                "latency_ms": {
                    "count": self._latency_count,
                    "sum": round(self._latency_sum_ms, 3),
                    "avg": round(avg, 3),
                    "max": round(self._latency_max_ms, 3),
                },
                "top_throttled_keys": [
                    {"subject": subject, "denied": count} for subject, count in top
                ],
            }

    def prometheus(self) -> str:
        snap = self.snapshot()
        lines = [
            "# HELP quotaguard_checks_total Total rate-limit checks.",
            "# TYPE quotaguard_checks_total counter",
            f"quotaguard_checks_total {snap['checks_total']}",
            "# HELP quotaguard_allowed_total Allowed rate-limit checks.",
            "# TYPE quotaguard_allowed_total counter",
            f"quotaguard_allowed_total {snap['allowed_total']}",
            "# HELP quotaguard_denied_total Denied rate-limit checks.",
            "# TYPE quotaguard_denied_total counter",
            f"quotaguard_denied_total {snap['denied_total']}",
            "# HELP quotaguard_decisions_total Decisions by policy and algorithm.",
            "# TYPE quotaguard_decisions_total counter",
        ]
        by_policy: dict[str, dict[str, Any]] = snap["by_policy"]
        for policy_id, stats in sorted(by_policy.items()):
            algorithm = stats["algorithm"]
            labels = f'policy_id="{policy_id}",algorithm="{algorithm}"'
            lines.append(
                f'quotaguard_decisions_total{{{labels},decision="allowed"}} {stats["allowed"]}'
            )
            lines.append(
                f'quotaguard_decisions_total{{{labels},decision="denied"}} {stats["denied"]}'
            )
        latency = snap["latency_ms"]
        lines.extend(
            [
                "# HELP quotaguard_check_latency_ms_sum Sum of check latencies in milliseconds.",
                "# TYPE quotaguard_check_latency_ms_sum counter",
                f"quotaguard_check_latency_ms_sum {latency['sum']}",
                "# HELP quotaguard_check_latency_ms_count Number of timed checks.",
                "# TYPE quotaguard_check_latency_ms_count counter",
                f"quotaguard_check_latency_ms_count {latency['count']}",
                "# HELP quotaguard_check_latency_ms_max Maximum check latency in milliseconds.",
                "# TYPE quotaguard_check_latency_ms_max gauge",
                f"quotaguard_check_latency_ms_max {latency['max']}",
                "# HELP quotaguard_throttled_key_total Denials by subject.",
                "# TYPE quotaguard_throttled_key_total counter",
            ]
        )
        for item in snap["top_throttled_keys"]:
            subject = str(item["subject"]).replace("\\", "\\\\").replace('"', '\\"')
            lines.append(
                f'quotaguard_throttled_key_total{{subject="{subject}"}} {item["denied"]}'
            )
        lines.append("")
        return "\n".join(lines)
