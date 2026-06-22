"""DNS query core logic — async resolver with multiple test modes."""

from __future__ import annotations

import asyncio
import itertools
import signal
import time

import dns.asyncresolver
import dns.exception
import dns.flags
import dns.message
import dns.name
import dns.query
import dns.rdatatype

from tqdm import tqdm

from dns_tester.domains import generate_random_subdomain, load_domains
from dns_tester.metrics import SlidingWindowStats
from dns_tester.models import (
    Protocol,
    QueryResult,
    QueryStatus,
    TestConfig,
    TestMode,
)


class GracefulStop:
    """Ctrl+C 优雅停止控制。"""

    def __init__(self):
        self._stop = asyncio.Event()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def request_stop(self):
        self._stop.set()

    def check(self) -> bool:
        """返回 True 表示需要停止。"""
        return self._stop.is_set()


def _extract_answers(answer) -> list[str]:
    """从 DNS 响应中提取答案记录。"""
    answers = []
    for rrset in answer.response.answer:
        for rr in rrset:
            answers.append(str(rr))
    return answers


def _extract_answers_from_wire(wire) -> list[str]:
    """从 DNS wire format 响应中提取答案记录。"""
    answers = []
    for rrset in wire.answer:
        for rr in rrset:
            answers.append(str(rr))
    return answers


async def query_single(
    server: str,
    domain: str,
    record_type: str,
    timeout: float,
    protocol: Protocol = Protocol.UDP,
    use_edns: bool = False,
) -> QueryResult:
    """Execute a single DNS query and return the result."""
    start = time.monotonic()
    try:
        resolver = dns.asyncresolver.Resolver()
        resolver.nameservers = [server]
        resolver.lifetime = timeout

        if use_edns:
            resolver.use_edns(0, payload=4096)

        if protocol == Protocol.DOT:
            # DNS-over-TLS
            qname = dns.name.from_text(domain)
            rdtype = dns.rdatatype.from_text(record_type)
            loop = asyncio.get_running_loop()
            wire = await loop.run_in_executor(
                None,
                lambda: dns.query.tls(
                    dns.message.make_query(qname, rdtype),
                    server,
                    timeout=timeout,
                ),
            )
            rcode = dns.rcode.to_text(wire.rcode())
            latency = time.monotonic() - start
            answers = _extract_answers_from_wire(wire)
            return QueryResult(
                domain=domain,
                record_type=record_type,
                latency=latency,
                status=QueryStatus.SUCCESS,
                response_code=rcode,
                answers=answers,
                timestamp=start,
            )

        if protocol == Protocol.TCP:
            resolver.transport = "tcp"

        answer = await resolver.resolve(domain, record_type)
        latency = time.monotonic() - start
        rcode = dns.rcode.to_text(answer.response.rcode())
        answers = _extract_answers(answer)

        return QueryResult(
            domain=domain,
            record_type=record_type,
            latency=latency,
            status=QueryStatus.SUCCESS,
            response_code=rcode,
            answers=answers,
            timestamp=start,
        )

    except dns.exception.Timeout:
        latency = time.monotonic() - start
        return QueryResult(
            domain=domain,
            record_type=record_type,
            latency=latency,
            status=QueryStatus.TIMEOUT,
            response_code="TIMEOUT",
            error="Query timed out",
            timestamp=start,
        )
    except Exception as e:
        latency = time.monotonic() - start
        return QueryResult(
            domain=domain,
            record_type=record_type,
            latency=latency,
            status=QueryStatus.ERROR,
            response_code="ERROR",
            error=str(e),
            timestamp=start,
        )


def _prepare_domains(config: TestConfig) -> list[str]:
    """Load and prepare domain list, applying random subdomain if needed."""
    base_domains = load_domains(config)
    if config.random_subdomain:
        return [generate_random_subdomain(d) for d in base_domains]
    return base_domains


def _domain_cycler(domains: list[str]):
    """Create an infinite cycling iterator over domains."""
    return itertools.cycle(domains)


async def run_burst(config: TestConfig, stop: GracefulStop) -> list[QueryResult]:
    """Burst mode: send N queries concurrently at once."""
    domains = _prepare_domains(config)
    cycler = _domain_cycler(domains)
    semaphore = asyncio.Semaphore(config.concurrency)
    stats = SlidingWindowStats()
    pbar = tqdm(total=config.count, desc="Burst", unit="query")
    results: list[QueryResult] = []

    async def _task(domain: str) -> QueryResult | None:
        if stop.check():
            return None
        async with semaphore:
            if stop.check():
                return None
            result = await query_single(
                config.server, domain, config.record_type,
                config.timeout, config.protocol, config.edns,
            )
            stats.add(result)
            pbar.set_postfix_str(stats.format_postfix())
            pbar.update(1)
            return result

    tasks = [asyncio.create_task(_task(next(cycler))) for _ in range(config.count)]

    # 等待所有任务，Ctrl+C 时取消剩余任务
    try:
        await asyncio.gather(*tasks)
    except asyncio.CancelledError:
        pass

    for t in tasks:
        if t.done() and not t.cancelled():
            r = t.result()
            if r is not None:
                results.append(r)

    pbar.close()
    return results


async def run_sustained(config: TestConfig, stop: GracefulStop) -> list[QueryResult]:
    """Sustained mode: send queries at a fixed QPS for a given duration."""
    domains = _prepare_domains(config)
    cycler = _domain_cycler(domains)
    semaphore = asyncio.Semaphore(config.concurrency)
    results: list[QueryResult] = []
    interval = 1.0 / config.qps if config.qps > 0 else 0.01
    total_queries = config.qps * config.duration
    stats = SlidingWindowStats()
    pbar = tqdm(total=total_queries, desc="Sustained", unit="query")

    async def _task(domain: str) -> None:
        async with semaphore:
            result = await query_single(
                config.server, domain, config.record_type,
                config.timeout, config.protocol, config.edns,
            )
            results.append(result)
            stats.add(result)
            pbar.set_postfix_str(stats.format_postfix())
            pbar.update(1)

    start_time = time.monotonic()
    tasks: list[asyncio.Task] = []

    while not stop.check() and time.monotonic() - start_time < config.duration:
        domain = next(cycler)
        task = asyncio.create_task(_task(domain))
        tasks.append(task)
        await asyncio.sleep(interval)

    # 等待正在执行的任务完成
    if tasks:
        try:
            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            pass

    pbar.close()
    return results


async def run_ramp(config: TestConfig, stop: GracefulStop) -> list[QueryResult]:
    """Ramp mode: gradually increase QPS from start_qps, stepping every step_duration."""
    domains = _prepare_domains(config)
    cycler = _domain_cycler(domains)
    semaphore = asyncio.Semaphore(config.concurrency)
    results: list[QueryResult] = []
    stats = SlidingWindowStats()
    pbar = tqdm(desc="Ramp", unit="query")

    async def _task(domain: str) -> None:
        async with semaphore:
            result = await query_single(
                config.server, domain, config.record_type,
                config.timeout, config.protocol, config.edns,
            )
            results.append(result)
            stats.add(result)
            pbar.set_postfix_str(stats.format_postfix())
            pbar.update(1)

    current_qps = config.start_qps
    while not stop.check() and current_qps <= config.max_qps:
        pbar.set_description(f"Ramp @ {current_qps} QPS")
        interval = 1.0 / current_qps if current_qps > 0 else 0.01
        step_start = time.monotonic()
        tasks: list[asyncio.Task] = []

        while not stop.check() and time.monotonic() - step_start < config.step_duration:
            domain = next(cycler)
            task = asyncio.create_task(_task(domain))
            tasks.append(task)
            await asyncio.sleep(interval)

        if tasks:
            try:
                await asyncio.gather(*tasks)
            except asyncio.CancelledError:
                pass
        current_qps += config.step

    pbar.close()
    return results


async def run_sequential(config: TestConfig, stop: GracefulStop) -> list[QueryResult]:
    """Sequential mode: query all domains one by one until the list is exhausted."""
    domains = _prepare_domains(config)
    results: list[QueryResult] = []
    stats = SlidingWindowStats()
    pbar = tqdm(total=len(domains), desc="Sequential", unit="query")

    for domain in domains:
        if stop.check():
            break
        result = await query_single(
            config.server, domain, config.record_type,
            config.timeout, config.protocol, config.edns,
        )
        results.append(result)
        stats.add(result)
        pbar.set_postfix_str(stats.format_postfix())
        pbar.update(1)

    pbar.close()
    return results


async def run_test(config: TestConfig) -> list[QueryResult]:
    """Main entry point: dispatch to the appropriate test mode."""
    stop = GracefulStop()
    loop = asyncio.get_running_loop()

    # 注册 Ctrl+C 信号处理
    def _handle_sigint():
        if stop.stopped:
            # 第二次 Ctrl+C，强制退出
            raise KeyboardInterrupt
        print("\n\n⚠️  收到 Ctrl+C，正在停止测试并生成报告...")
        stop.request_stop()

    original_handler = signal.getsignal(signal.SIGINT)
    loop.add_signal_handler(signal.SIGINT, _handle_sigint)

    try:
        mode_runners = {
            TestMode.BURST: run_burst,
            TestMode.SUSTAINED: run_sustained,
            TestMode.RAMP: run_ramp,
            TestMode.SEQUENTIAL: run_sequential,
        }
        runner = mode_runners[config.mode]
        return await runner(config, stop)
    finally:
        # 恢复原始信号处理器
        loop.remove_signal_handler(signal.SIGINT)
        signal.signal(signal.SIGINT, original_handler)
