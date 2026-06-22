"""Basic tests for the DNS tester."""

import pytest
from dns_tester.models import TestConfig, TestMode, Protocol, QueryStatus, QueryResult
from dns_tester.domains import (
    BUILTIN_DOMAINS,
    generate_random_subdomain,
    load_domains,
)
from dns_tester.metrics import calculate_stats, _percentile


class TestDomains:
    def test_builtin_domains_count(self):
        assert len(BUILTIN_DOMAINS) >= 100

    def test_random_subdomain_format(self):
        sub = generate_random_subdomain("google.com")
        parts = sub.split(".")
        assert len(parts) == 3
        assert parts[1] == "google"
        assert parts[2] == "com"
        assert len(parts[0]) == 8

    def test_load_domains_default(self):
        config = TestConfig(server="8.8.8.8")
        domains = load_domains(config)
        assert len(domains) >= 100

    def test_load_domains_inline(self):
        config = TestConfig(server="8.8.8.8", domains=["a.com", "b.com"])
        domains = load_domains(config)
        assert domains == ["a.com", "b.com"]

    def test_load_domains_file(self, tmp_path):
        f = tmp_path / "domains.txt"
        f.write_text("example.com\ntest.com\n# comment\n")
        config = TestConfig(server="8.8.8.8", domains_file=str(f))
        domains = load_domains(config)
        assert domains == ["example.com", "test.com"]


class TestMetrics:
    def test_empty_results(self):
        stats = calculate_stats([])
        assert stats.total_requests == 0

    def test_percentile(self):
        data = [1.0, 2.0, 3.0, 4.0, 5.0]
        assert _percentile(data, 50) == 3.0
        assert _percentile(data, 0) == 1.0
        assert _percentile(data, 100) == 5.0

    def test_stats_calculation(self):
        results = [
            QueryResult("a.com", "A", 0.01, QueryStatus.SUCCESS, "NOERROR"),
            QueryResult("b.com", "A", 0.02, QueryStatus.SUCCESS, "NOERROR"),
            QueryResult("c.com", "A", 0.05, QueryStatus.TIMEOUT, "TIMEOUT"),
        ]
        stats = calculate_stats(results)
        assert stats.total_requests == 3
        assert stats.success_count == 2
        assert stats.timeout_count == 1
        assert stats.latency_min == 0.01


class TestCLI:
    def test_parse_burst(self):
        from dns_tester.cli import parse_args
        config = parse_args(["--server", "8.8.8.8", "--mode", "burst", "-n", "100", "-c", "10"])
        assert config.server == "8.8.8.8"
        assert config.mode == TestMode.BURST
        assert config.count == 100
        assert config.concurrency == 10

    def test_parse_sustained(self):
        from dns_tester.cli import parse_args
        config = parse_args(["--server", "1.1.1.1", "--mode", "sustained", "--qps", "200", "--duration", "30"])
        assert config.mode == TestMode.SUSTAINED
        assert config.qps == 200
        assert config.duration == 30

    def test_parse_csv_requires_file(self):
        from dns_tester.cli import parse_args
        with pytest.raises(SystemExit):
            parse_args(["--server", "8.8.8.8", "--output", "csv"])
