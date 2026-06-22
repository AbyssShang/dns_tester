"""结果输出: 终端表格 / CSV / JSON 导出。"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from tabulate import tabulate

from dns_tester.models import QueryResult, QueryStatus, StatsSummary

# ANSI 颜色码
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"
BOLD = "\033[1m"
RESET = "\033[0m"


def _color_value(value: float, thresholds: tuple[float, float] = (0.01, 0.1)) -> str:
    """为延迟值着色: 绿色 < 10ms, 黄色 < 100ms, 红色 >= 100ms。"""
    low, high = thresholds
    if value < low:
        return f"{GREEN}{value*1000:.2f}ms{RESET}"
    elif value < high:
        return f"{YELLOW}{value*1000:.2f}ms{RESET}"
    else:
        return f"{RED}{value*1000:.2f}ms{RESET}"


def print_terminal_report(stats: StatsSummary, server: str, mode: str) -> None:
    """打印彩色终端报告。"""
    print()
    print(f"{BOLD}{CYAN}{'='*60}{RESET}")
    print(f"{BOLD}{CYAN}  DNS 服务器性能测试报告{RESET}")
    print(f"{BOLD}{CYAN}{'='*60}{RESET}")
    print()

    # 总览
    success_rate = (stats.success_count / stats.total_requests * 100) if stats.total_requests else 0
    rate_color = GREEN if success_rate >= 99 else YELLOW if success_rate >= 95 else RED

    overview = [
        ["服务器", server],
        ["模式", mode],
        ["总请求数", stats.total_requests],
        ["成功", f"{GREEN}{stats.success_count}{RESET}"],
        ["超时", f"{YELLOW}{stats.timeout_count}{RESET}"],
        ["错误", f"{RED}{stats.error_count}{RESET}"],
        ["成功率", f"{rate_color}{success_rate:.1f}%{RESET}"],
        ["总耗时", f"{stats.total_duration:.3f}s"],
        ["实际 QPS", f"{stats.actual_qps:.1f}"],
    ]
    print(tabulate(overview, tablefmt="simple"))
    print()

    # 延迟
    print(f"{BOLD}延迟 (成功查询):{RESET}")
    latency_table = [
        ["最小", _color_value(stats.latency_min)],
        ["平均", _color_value(stats.latency_avg)],
        ["中位数", _color_value(stats.latency_median)],
        ["P90", _color_value(stats.latency_p90)],
        ["P95", _color_value(stats.latency_p95)],
        ["P99", _color_value(stats.latency_p99)],
        ["最大", _color_value(stats.latency_max)],
    ]
    print(tabulate(latency_table, tablefmt="simple"))
    print()

    # 响应码分布
    if stats.rcode_distribution:
        print(f"{BOLD}响应码分布:{RESET}")
        rcode_table = [[code, count] for code, count in sorted(stats.rcode_distribution.items())]
        print(tabulate(rcode_table, headers=["响应码", "数量"], tablefmt="simple"))
        print()

    print(f"{BOLD}{CYAN}{'='*60}{RESET}")
    print()


def print_query_results(results: list[QueryResult], limit: int = 50) -> None:
    """打印详细查询结果（输出到文件时使用）。"""
    if not results:
        return

    print(f"\n{BOLD}查询结果 (前 {min(limit, len(results))} 条):{RESET}")
    table = []
    for r in results[:limit]:
        status_color = GREEN if r.status == QueryStatus.SUCCESS else YELLOW if r.status == QueryStatus.TIMEOUT else RED
        latency_ms = f"{r.latency * 1000:.2f}ms"
        # 截断响应内容显示
        answers_str = " | ".join(r.answers) if r.answers else ""
        if len(answers_str) > 50:
            answers_str = answers_str[:47] + "..."
        table.append([
            r.domain,
            r.record_type,
            f"{status_color}{r.status.value}{RESET}",
            r.response_code,
            latency_ms,
            answers_str,
        ])

    print(tabulate(table, headers=["域名", "类型", "状态", "响应码", "延迟", "响应内容"], tablefmt="simple"))
    if len(results) > limit:
        print(f"... 共 {len(results)} 条结果，完整数据请查看导出文件")
    print()


def export_csv(results: list[QueryResult], filepath: str) -> None:
    """导出原始查询结果为 CSV。"""
    path = Path(filepath)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["域名", "记录类型", "延迟_ms", "状态", "响应码", "响应内容", "错误信息"])
        for r in results:
            writer.writerow([
                r.domain,
                r.record_type,
                round(r.latency * 1000, 3),
                r.status.value,
                r.response_code,
                " | ".join(r.answers) if r.answers else "",
                r.error or "",
            ])
    print(f"{GREEN}CSV 已导出: {filepath}{RESET}")


def export_json(results: list[QueryResult], stats: StatsSummary, filepath: str, server: str, mode: str) -> None:
    """导出完整报告为 JSON。"""
    data = {
        "config": {"server": server, "mode": mode},
        "stats": {
            "total_requests": stats.total_requests,
            "success_count": stats.success_count,
            "timeout_count": stats.timeout_count,
            "error_count": stats.error_count,
            "actual_qps": stats.actual_qps,
            "total_duration": stats.total_duration,
            "latency": {
                "min_ms": round(stats.latency_min * 1000, 3),
                "avg_ms": round(stats.latency_avg * 1000, 3),
                "median_ms": round(stats.latency_median * 1000, 3),
                "p90_ms": round(stats.latency_p90 * 1000, 3),
                "p95_ms": round(stats.latency_p95 * 1000, 3),
                "p99_ms": round(stats.latency_p99 * 1000, 3),
                "max_ms": round(stats.latency_max * 1000, 3),
            },
            "rcode_distribution": stats.rcode_distribution,
        },
        "results": [
            {
                "domain": r.domain,
                "record_type": r.record_type,
                "latency_ms": round(r.latency * 1000, 3),
                "status": r.status.value,
                "response_code": r.response_code,
                "answers": r.answers,
                "error": r.error,
            }
            for r in results
        ],
    }
    path = Path(filepath)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{GREEN}JSON 已导出: {filepath}{RESET}")
