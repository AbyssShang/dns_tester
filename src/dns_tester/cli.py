"""CLI 入口 — 参数解析与主流程。"""

from __future__ import annotations

import argparse
import asyncio
import sys

import dns.resolver

from dns_tester.domains import PRESETS, load_domains
from dns_tester.metrics import calculate_stats
from dns_tester.models import Protocol, TestConfig, TestMode
from dns_tester.reporter import export_csv, export_json, print_query_results, print_terminal_report
from dns_tester.resolver import run_test


def get_system_dns() -> str:
    """获取系统默认 DNS 服务器地址。"""
    resolver = dns.resolver.Resolver()
    return resolver.nameservers[0]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dns-tester",
        description="DNS 服务器性能测试工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
测试模式:
  burst       瞬间发送 N 个并发请求，测试峰值吞吐能力
              示例: dns-tester --server 8.8.8.8 --mode burst -n 1000 -c 100

  sustained   以固定 QPS 持续发送请求，测试稳定性
              示例: dns-tester --server 8.8.8.8 --mode sustained --qps 200 --duration 30

  ramp        逐步增加 QPS，找到服务器性能瓶颈
              示例: dns-tester --server 8.8.8.8 --mode ramp --start-qps 50 --step 50

  sequential  逐个查询所有域名，查询完列表即停止
              示例: dns-tester --server 8.8.8.8 --mode sequential --domains-file domains.txt

域名来源 (优先级: --domains > --domains-file > --domains-url > --preset > 内置):
  --domains "a.com,b.com"            命令行直接指定，逗号分隔
  --domains-file domains.txt         从文件加载，每行一个域名 (自动识别 dnsmasq conf 格式)
  --domains-url https://example.com  从 URL 加载 (自动识别 dnsmasq conf 格式，需代理时用 --proxy)
  --preset china                     内置预设: dnsmasq-china-list + Tranco top-1M (~110 万域名)
  (不指定)                           使用内置 100+ 热门域名

传输协议:
  udp   标准 DNS over UDP (默认，最快)
  tcp   DNS over TCP (大响应更可靠)
  dot   DNS over TLS (加密，端口 853)

输出格式:
  terminal  终端彩色表格，含延迟百分位 (默认)
  csv       每条查询一行的原始数据
  json      完整报告: 配置 + 统计 + 所有查询结果

使用示例:
  # 快速测试 (使用系统默认 DNS + 内置域名)
  dns-tester --mode burst -n 100 -c 20

  # 高并发压力测试
  dns-tester --server 8.8.8.8 --mode burst -n 5000 -c 500

  # 持续负载测试 60 秒
  dns-tester --server 8.8.8.8 --mode sustained --qps 500 --duration 60

  # 爬坡测试，找性能天花板
  dns-tester --server 8.8.8.8 --mode ramp --start-qps 100 --step 100 --step-duration 10 --max-qps 2000

  # 使用中国域名列表测试 (110 万+ 域名)
  dns-tester --server 114.114.114.114 --mode burst -n 1000 -c 100 --preset china

  # 查询 AAAA 记录，使用 TCP
  dns-tester --server 8.8.8.8 --mode burst -n 200 --record-type AAAA --protocol tcp

  # 随机子域名绕过 DNS 缓存
  dns-tester --server 8.8.8.8 --mode burst -n 500 --random-subdomain

  # DNS-over-TLS 加密测试
  dns-tester --server 1.1.1.1 --mode burst -n 200 --protocol dot

  # 从文件加载域名
  dns-tester --server 8.8.8.8 --mode burst -n 500 --domains-file my_domains.txt

  # 从 URL 加载域名 (支持 dnsmasq conf 格式)
  dns-tester --server 8.8.8.8 --mode burst -n 500 --domains-url https://example.com/domains.conf

  # 通过代理加载域名
  dns-tester --server 8.8.8.8 --mode burst -n 500 --preset china --proxy http://192.168.1.1:7890

  # 导出 JSON 报告
  dns-tester --server 8.8.8.8 --mode burst -n 500 --output json --file report.json

  # 导出 CSV 用于分析
  dns-tester --server 8.8.8.8 --mode burst -n 500 --output csv --file result.csv

输出指标说明:
  QPS          实际每秒查询数
  Latency      延迟: 最小 / 平均 / 中位数 / P90 / P95 / P99 / 最大 (毫秒)
  Success Rate 查询成功率百分比
  RCode        DNS 响应码分布 (NOERROR, NXDOMAIN, SERVFAIL 等)
""",
    )

    # DNS 服务器 (可选，默认使用系统 DNS)
    parser.add_argument(
        "--server",
        help="目标 DNS 服务器 IP 地址 (如 8.8.8.8, 1.1.1.1, 114.114.114.114). 不指定则使用系统默认 DNS",
    )

    # 测试模式
    parser.add_argument(
        "--mode", choices=["burst", "sustained", "ramp", "sequential"], default="burst",
        help="测试模式: burst(峰值吞吐) / sustained(稳定性) / ramp(找瓶颈) / sequential(顺序查询完所有域名). 默认: burst",
    )

    # 域名来源
    domain_group = parser.add_argument_group(
        "域名来源 (优先级: --domains > --domains-file > --domains-url > --preset > 内置)"
    )
    domain_group.add_argument(
        "--domains",
        help="逗号分隔的域名列表，如 \"google.com,github.com\"",
    )
    domain_group.add_argument(
        "--domains-file",
        help="域名文件路径，每行一个 (自动识别 dnsmasq conf 格式如 server=/domain/IP)",
    )
    domain_group.add_argument(
        "--domains-url",
        help="从 URL 获取域名列表 (自动识别 dnsmasq conf 格式，需代理时配合 --proxy)",
    )
    preset_names = list(PRESETS.keys())
    domain_group.add_argument(
        "--preset", choices=preset_names,
        help=f"内置预设域名列表: {', '.join(preset_names)} (~110 万域名，来自 dnsmasq-china-list + Tranco top-1M)",
    )
    domain_group.add_argument(
        "--proxy",
        help="获取 URL 时使用的代理，如 http://192.168.1.1:7890 或 socks5://host:port",
    )
    domain_group.add_argument(
        "--random-subdomain", action="store_true",
        help="为每个域名添加随机 8 位前缀 (如 a8f3k2x9.google.com) 绕过 DNS 缓存",
    )

    # 查询选项
    query_group = parser.add_argument_group("查询选项")
    query_group.add_argument(
        "--record-type", default="A",
        choices=["A", "AAAA", "MX", "NS", "TXT", "SOA", "CNAME", "ANY"],
        help="DNS 记录类型. 默认: A",
    )
    query_group.add_argument(
        "--protocol", choices=["udp", "tcp", "dot"], default="udp",
        help="传输协议: udp(快速) / tcp(可靠) / dot(加密 TLS，端口 853). 默认: udp",
    )
    query_group.add_argument(
        "--timeout", type=float, default=5.0,
        help="单次查询超时时间(秒). 超时的查询计入 timeout 统计. 默认: 5.0",
    )
    query_group.add_argument(
        "--edns", action="store_true",
        help="启用 EDNS(0)，使用 4096 字节负载，支持更大的响应",
    )

    # 并发控制
    parser.add_argument(
        "-c", "--concurrency", type=int, default=50,
        help="最大并发查询数 (信号量限制). 默认: 50",
    )

    # Burst 模式
    burst_group = parser.add_argument_group("Burst 模式选项 (--mode burst 时生效)")
    burst_group.add_argument(
        "-n", "--count", type=int, default=100,
        help="突发查询总数. 默认: 100",
    )

    # Sustained 模式
    sustained_group = parser.add_argument_group("Sustained 模式选项 (--mode sustained 时生效)")
    sustained_group.add_argument(
        "--qps", type=int, default=100,
        help="目标每秒查询数. 默认: 100",
    )
    sustained_group.add_argument(
        "--duration", type=int, default=10,
        help="持续测试时长(秒). 默认: 10",
    )

    # Ramp 模式
    ramp_group = parser.add_argument_group("Ramp 模式选项 (--mode ramp 时生效)")
    ramp_group.add_argument(
        "--start-qps", type=int, default=50,
        help="起始 QPS. 默认: 50",
    )
    ramp_group.add_argument(
        "--step", type=int, default=50,
        help="每轮 QPS 增量. 默认: 50",
    )
    ramp_group.add_argument(
        "--step-duration", type=int, default=10,
        help="每轮持续时间(秒). 默认: 10",
    )
    ramp_group.add_argument(
        "--max-qps", type=int, default=1000,
        help="QPS 上限，达到后停止爬坡. 默认: 1000",
    )

    # 输出选项
    output_group = parser.add_argument_group("输出选项")
    output_group.add_argument(
        "--output", choices=["terminal", "csv", "json"], default="terminal",
        help="输出格式: terminal(彩色表格) / csv(原始数据) / json(完整报告). 默认: terminal",
    )
    output_group.add_argument(
        "--file",
        help="输出文件路径. --output 为 csv 或 json 时必填",
    )

    return parser


def parse_args(args: list[str] | None = None) -> TestConfig:
    """解析 CLI 参数为 TestConfig。"""
    parser = build_parser()
    ns = parser.parse_args(args)

    # 验证输出选项
    if ns.output in ("csv", "json") and not ns.file:
        parser.error(f"--output {ns.output} 时必须指定 --file")

    # 未指定 DNS 服务器时使用系统默认
    server_explicit = bool(ns.server)
    server = ns.server if ns.server else get_system_dns()

    # 解析内联域名
    domain_list = []
    if ns.domains:
        domain_list = [d.strip() for d in ns.domains.split(",") if d.strip()]

    return TestConfig(
        server=server,
        server_explicit=server_explicit,
        mode=TestMode(ns.mode),
        domains=domain_list,
        domains_file=ns.domains_file,
        domains_url=ns.domains_url,
        preset=ns.preset,
        proxy=ns.proxy,
        random_subdomain=ns.random_subdomain,
        record_type=ns.record_type,
        protocol=Protocol(ns.protocol),
        timeout=ns.timeout,
        edns=ns.edns,
        concurrency=ns.concurrency,
        count=ns.count,
        qps=ns.qps,
        duration=ns.duration,
        start_qps=ns.start_qps,
        step=ns.step,
        step_duration=ns.step_duration,
        max_qps=ns.max_qps,
        output=ns.output,
        file=ns.file,
    )


def main(args: list[str] | None = None) -> None:
    """主入口。"""
    config = parse_args(args)

    # 显示配置摘要
    domains = load_domains(config)
    domain_source = (
        "命令行" if config.domains
        else "文件" if config.domains_file
        else "URL" if config.domains_url
        else f"预设:{config.preset}" if config.preset
        else "内置"
    )
    random_note = " (随机子域名)" if config.random_subdomain else ""
    server_note = "" if config.server_explicit else " (系统默认)"
    print(f"服务器: {config.server}{server_note}")
    print(f"模式: {config.mode.value}")
    print(f"域名: {len(domains)} 个 (来源: {domain_source}{random_note})")
    print(f"记录类型: {config.record_type} | 协议: {config.protocol.value}")
    print(f"并发数: {config.concurrency} | 超时: {config.timeout}s")
    print()

    # 执行测试
    interrupted = False
    try:
        results = asyncio.run(run_test(config))
    except KeyboardInterrupt:
        interrupted = True
        results = []

    if not results:
        print("\n⚠️  没有收集到任何查询结果。")
        return

    if interrupted:
        print(f"\n⚠️  测试被中断，已收集 {len(results)} 条查询结果，生成部分报告：")

    # 计算统计
    stats = calculate_stats(results)

    # 输出结果
    if config.output == "terminal":
        print_terminal_report(stats, config.server, config.mode.value)
    elif config.output == "csv":
        export_csv(results, config.file)
        print_terminal_report(stats, config.server, config.mode.value)
        print_query_results(results)
    elif config.output == "json":
        export_json(results, stats, config.file, config.server, config.mode.value)
        print_terminal_report(stats, config.server, config.mode.value)
        print_query_results(results)


if __name__ == "__main__":
    main()
