"""Data models for DNS testing."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class TestMode(Enum):
    BURST = "burst"
    SUSTAINED = "sustained"
    RAMP = "ramp"
    SEQUENTIAL = "sequential"


class Protocol(Enum):
    UDP = "udp"
    TCP = "tcp"
    DOT = "dot"


class QueryStatus(Enum):
    SUCCESS = "success"
    TIMEOUT = "timeout"
    ERROR = "error"


@dataclass
class TestConfig:
    """All configuration parameters for a test run."""

    server: str
    server_explicit: bool = True  # 是否由用户显式指定
    mode: TestMode = TestMode.BURST
    domains: list[str] = field(default_factory=list)
    domains_file: Optional[str] = None
    domains_url: Optional[str] = None
    preset: Optional[str] = None
    proxy: Optional[str] = None
    random_subdomain: bool = False
    record_type: str = "A"
    protocol: Protocol = Protocol.UDP
    timeout: float = 5.0
    edns: bool = False
    concurrency: int = 50

    # burst mode
    count: int = 100

    # sustained mode
    qps: int = 100
    duration: int = 10

    # ramp mode
    start_qps: int = 50
    step: int = 50
    step_duration: int = 10
    max_qps: int = 1000

    # output
    output: str = "terminal"  # terminal / csv / json
    file: Optional[str] = None


@dataclass
class QueryResult:
    """Result of a single DNS query."""

    domain: str
    record_type: str
    latency: float  # seconds
    status: QueryStatus
    response_code: str = ""
    answers: list[str] = field(default_factory=list)  # DNS 响应内容
    error: Optional[str] = None
    timestamp: float = 0.0


@dataclass
class StatsSummary:
    """Aggregated statistics from a test run."""

    total_requests: int = 0
    success_count: int = 0
    timeout_count: int = 0
    error_count: int = 0

    actual_qps: float = 0.0
    total_duration: float = 0.0

    latency_min: float = 0.0
    latency_avg: float = 0.0
    latency_median: float = 0.0
    latency_p90: float = 0.0
    latency_p95: float = 0.0
    latency_p99: float = 0.0
    latency_max: float = 0.0

    rcode_distribution: dict[str, int] = field(default_factory=dict)
