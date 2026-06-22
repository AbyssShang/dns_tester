"""Metrics collection and statistical calculation."""

from __future__ import annotations

import time
from collections import deque

from dns_tester.models import QueryResult, QueryStatus, StatsSummary


class SlidingWindowStats:
    """滑动窗口统计，用于实时进度显示。"""

    def __init__(self, window_seconds: float = 5.0):
        self._window = window_seconds
        self._entries: deque[tuple[float, float, bool]] = deque()  # (timestamp, latency, is_success)
        self._total_count = 0
        self._success_count = 0
        self._timeout_count = 0
        self._error_count = 0

    def add(self, result: QueryResult) -> None:
        """添加一个查询结果。"""
        now = time.monotonic()
        self._entries.append((now, result.latency, result.status == QueryStatus.SUCCESS))
        self._total_count += 1
        if result.status == QueryStatus.SUCCESS:
            self._success_count += 1
        elif result.status == QueryStatus.TIMEOUT:
            self._timeout_count += 1
        else:
            self._error_count += 1
        self._cleanup(now)

    def _cleanup(self, now: float) -> None:
        """移除窗口外的旧数据。"""
        cutoff = now - self._window
        while self._entries and self._entries[0][0] < cutoff:
            self._entries.popleft()

    @property
    def window_qps(self) -> float:
        """窗口内的实时 QPS。"""
        if len(self._entries) < 2:
            return 0.0
        duration = self._entries[-1][0] - self._entries[0][0]
        return len(self._entries) / duration if duration > 0 else 0.0

    @property
    def window_avg_latency_ms(self) -> float:
        """窗口内的平均延迟（毫秒）。"""
        if not self._entries:
            return 0.0
        latencies = [e[1] for e in self._entries]
        return sum(latencies) / len(latencies) * 1000

    @property
    def window_success_rate(self) -> float:
        """窗口内的成功率。"""
        if not self._entries:
            return 0.0
        successes = sum(1 for e in self._entries if e[2])
        return successes / len(self._entries) * 100

    @property
    def total_error_rate(self) -> float:
        """总体错误率。"""
        if self._total_count == 0:
            return 0.0
        return (self._timeout_count + self._error_count) / self._total_count * 100

    def format_postfix(self) -> str:
        """格式化为 tqdm postfix 字符串。"""
        return (
            f"QPS:{self.window_qps:.0f} "
            f"Lat:{self.window_avg_latency_ms:.1f}ms "
            f"Err:{self.total_error_rate:.1f}%"
        )


def _percentile(sorted_data: list[float], p: float) -> float:
    """Calculate the p-th percentile from a sorted list."""
    if not sorted_data:
        return 0.0
    k = (len(sorted_data) - 1) * (p / 100.0)
    f = int(k)
    c = f + 1
    if c >= len(sorted_data):
        return sorted_data[-1]
    d = k - f
    return sorted_data[f] + d * (sorted_data[c] - sorted_data[f])


def calculate_stats(results: list[QueryResult]) -> StatsSummary:
    """Calculate aggregated statistics from query results."""
    if not results:
        return StatsSummary()

    success_results = [r for r in results if r.status == QueryStatus.SUCCESS]
    timeout_results = [r for r in results if r.status == QueryStatus.TIMEOUT]
    error_results = [r for r in results if r.status == QueryStatus.ERROR]

    latencies = sorted(r.latency for r in results)
    success_latencies = sorted(r.latency for r in success_results)

    # Calculate total duration from first to last query
    timestamps = [r.timestamp for r in results if r.timestamp > 0]
    if len(timestamps) >= 2:
        total_duration = max(timestamps) - min(timestamps)
    else:
        total_duration = sum(latencies)

    actual_qps = len(results) / total_duration if total_duration > 0 else 0.0

    # Response code distribution
    rcode_dist: dict[str, int] = {}
    for r in results:
        code = r.response_code or "UNKNOWN"
        rcode_dist[code] = rcode_dist.get(code, 0) + 1

    return StatsSummary(
        total_requests=len(results),
        success_count=len(success_results),
        timeout_count=len(timeout_results),
        error_count=len(error_results),
        actual_qps=round(actual_qps, 2),
        total_duration=round(total_duration, 3),
        latency_min=round(min(success_latencies), 6) if success_latencies else 0.0,
        latency_avg=round(sum(success_latencies) / len(success_latencies), 6) if success_latencies else 0.0,
        latency_median=round(_percentile(success_latencies, 50), 6) if success_latencies else 0.0,
        latency_p90=round(_percentile(success_latencies, 90), 6) if success_latencies else 0.0,
        latency_p95=round(_percentile(success_latencies, 95), 6) if success_latencies else 0.0,
        latency_p99=round(_percentile(success_latencies, 99), 6) if success_latencies else 0.0,
        latency_max=round(max(success_latencies), 6) if success_latencies else 0.0,
        rcode_distribution=rcode_dist,
    )
