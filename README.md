# DNS 服务器性能测试工具

一个用 Python 编写的 DNS 服务器性能测试工具，支持多种测试模式、多种域名来源和多种输出格式。

## 功能特性

- **自动检测系统 DNS**: 不指定 `--server` 时自动使用系统默认 DNS
- **Ctrl+C 优雅停止**: 按 Ctrl+C 中断测试，自动输出已收集数据的报告
- **四种测试模式**: burst (突发) / sustained (持续) / ramp (爬坡) / sequential (顺序查询)
- **多种记录类型**: A, AAAA, MX, NS, TXT, SOA, CNAME, ANY
- **多协议支持**: UDP / TCP / DNS-over-TLS (DoT)
- **高并发**: asyncio 异步架构，可配置并发数
- **内置 100+ 热门域名**: 无需手动准备域名列表
- **预设域名列表**: 内置 110 万+ 域名 (dnsmasq-china-list + Tranco top-1M)
- **dnsmasq conf 格式支持**: 自动解析 `server=/domain/IP` 格式
- **随机子域名**: 绕过 DNS 缓存，测试真实解析性能
- **代理支持**: 通过 `--proxy` 配置 HTTP/SOCKS 代理获取域名列表
- **完整指标**: 延迟百分位 (p50/p90/p95/p99)、响应码分布、QPS
- **多格式输出**: 终端彩色表格 / CSV / JSON

## 安装

确保已安装 [uv](https://docs.astral.sh/uv/)，然后：

```bash
# 安装依赖
uv sync

# 查看帮助
uv run dns-tester --help
```

## 使用方法

### 快速开始

```bash
# 使用系统默认 DNS + 内置域名，最简启动
uv run dns-tester --mode burst -n 100 -c 20

# 指定 DNS 服务器
uv run dns-tester --server 8.8.8.8 --mode burst -n 100 -c 20
```

### 四种测试模式

```bash
# Burst (突发): 瞬间发送 N 个并发请求，测试峰值吞吐
uv run dns-tester --server 8.8.8.8 --mode burst -n 1000 -c 100

# Sustained (持续): 以固定 QPS 持续发送，测试稳定性
uv run dns-tester --server 8.8.8.8 --mode sustained --qps 200 --duration 30

# Ramp (爬坡): 逐步增加 QPS，找到性能瓶颈
uv run dns-tester --server 8.8.8.8 --mode ramp --start-qps 50 --step 50 --step-duration 10

# Sequential (顺序): 逐个查询所有域名，查完即停
uv run dns-tester --server 8.8.8.8 --mode sequential --domains-file domains.txt
```

### 域名来源

域名来源优先级: `--domains` > `--domains-file` > `--domains-url` > `--preset` > 内置

```bash
# 使用内置 100+ 域名 (默认)
uv run dns-tester --server 8.8.8.8 --mode burst -n 500

# 命令行指定
uv run dns-tester --server 8.8.8.8 --domains "google.com,github.com"

# 从文件加载 (每行一个域名，自动识别 dnsmasq conf 格式)
uv run dns-tester --server 8.8.8.8 --domains-file my_domains.txt

# 从 URL 加载 (自动识别 dnsmasq conf 格式)
uv run dns-tester --server 8.8.8.8 --domains-url "https://example.com/domains.conf"

# 使用预设: china (110 万+ 域名)
uv run dns-tester --server 114.114.114.114 --mode burst -n 1000 --preset china

# 通过代理获取域名列表
uv run dns-tester --server 8.8.8.8 --preset china --proxy http://192.168.1.1:7890

# 随机子域名 (绕过 DNS 缓存)
uv run dns-tester --server 8.8.8.8 --mode burst -n 500 --random-subdomain
```

### 查询选项

```bash
# 查询 AAAA 记录
uv run dns-tester --server 8.8.8.8 --record-type AAAA

# 使用 TCP 协议
uv run dns-tester --server 8.8.8.8 --protocol tcp

# 使用 DNS-over-TLS (加密，端口 853)
uv run dns-tester --server 1.1.1.1 --protocol dot

# 启用 EDNS(0)
uv run dns-tester --server 8.8.8.8 --edns

# 设置超时时间
uv run dns-tester --server 8.8.8.8 --timeout 2.0
```

### 输出格式

```bash
# 终端彩色表格 (默认)
uv run dns-tester --server 8.8.8.8 --mode burst -n 500

# 导出 CSV
uv run dns-tester --server 8.8.8.8 --mode burst -n 500 --output csv --file result.csv

# 导出 JSON 完整报告
uv run dns-tester --server 8.8.8.8 --mode burst -n 500 --output json --file report.json
```

## 测试模式说明

| 模式 | 说明 | 适用场景 |
|------|------|----------|
| `burst` | 瞬间发送 N 个并发请求 | 测试服务器峰值吞吐能力 |
| `sustained` | 以固定 QPS 持续发送 T 秒 | 测试服务器稳定性和持续性能 |
| `ramp` | 从低 QPS 逐步增加 | 找到服务器性能瓶颈和极限 |
| `sequential` | 逐个查询所有域名，查完即停 | 完整遍历域名列表，测试每个域名的解析 |

## 传输协议说明

| 协议 | 说明 | 适用场景 |
|------|------|----------|
| `udp` | 标准 DNS over UDP | 默认，速度最快 |
| `tcp` | DNS over TCP | 大响应更可靠 |
| `dot` | DNS over TLS (端口 853) | 加密传输，隐私保护 |

## 输出指标说明

| 指标 | 说明 |
|------|------|
| QPS | 实际每秒查询数 |
| 延迟 最小/平均/中位数 | 延迟基本统计 |
| 延迟 P90/P95/P99 | 延迟百分位数，反映尾部延迟 |
| 成功率 | 成功查询百分比 |
| 响应码分布 | DNS 响应码统计 (NOERROR, NXDOMAIN, SERVFAIL 等) |

## 示例输出

```
============================================================
  DNS 服务器性能测试报告
============================================================

服务器      8.8.8.8
模式        burst
总请求数    1000
成功        998
超时        2
错误        0
成功率       99.8%
总耗时       2.341s
实际 QPS    427.2

延迟 (成功查询):
最小    2.15ms
平均    12.34ms
中位数   8.56ms
P90    25.12ms
P95    45.67ms
P99    89.23ms
最大   156.78ms

响应码分布:
响应码      数量
-------  -------
NOERROR     998
TIMEOUT       2
============================================================
```

## 项目结构

```
dns_tester/
├── pyproject.toml                  # 项目配置
├── README.md                       # 本文档
├── domains_china.txt               # 中国域名列表 (110 万+)
├── src/dns_tester/
│   ├── __init__.py
│   ├── __main__.py                 # python -m dns_tester 入口
│   ├── cli.py                      # CLI 参数解析与主流程
│   ├── models.py                   # 数据模型
│   ├── domains.py                  # 域名加载 (内置/文件/URL/预设)
│   ├── resolver.py                 # DNS 异步查询核心
│   ├── metrics.py                  # 统计计算
│   └── reporter.py                 # 结果输出
└── tests/
    └── test_resolver.py            # 单元测试
```

## 运行测试

```bash
uv run pytest tests/ -v
```

## License

MIT
