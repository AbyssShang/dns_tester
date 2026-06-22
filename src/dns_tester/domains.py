"""Domain list management: built-in defaults, file/URL loading, random subdomain generation."""

from __future__ import annotations

import re
import random
import string
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import TestConfig

# Well-known preset domain list URLs
PRESETS: dict[str, str] = {
    "china": "https://raw.githubusercontent.com/felixonmars/dnsmasq-china-list/refs/heads/master/accelerated-domains.china.conf",
}

# 100+ popular domains (global + China)
BUILTIN_DOMAINS: list[str] = [
    # Global top sites
    "google.com", "youtube.com", "facebook.com", "twitter.com", "instagram.com",
    "wikipedia.org", "amazon.com", "reddit.com", "tiktok.com", "linkedin.com",
    "netflix.com", "microsoft.com", "apple.com", "github.com", "stackoverflow.com",
    "cloudflare.com", "aws.amazon.com", "azure.microsoft.com", "zoom.us", "slack.com",
    "discord.com", "twitch.tv", "pinterest.com", "tumblr.com", "quora.com",
    "medium.com", "dropbox.com", "spotify.com", "paypal.com", "ebay.com",
    "cnn.com", "bbc.com", "nytimes.com", "theguardian.com", "reuters.com",
    "yahoo.com", "bing.com", "duckduckgo.com", "brave.com", "opera.com",
    "wordpress.com", "wix.com", "squarespace.com", "shopify.com", "etsy.com",
    "adobe.com", "salesforce.com", "oracle.com", "ibm.com", "intel.com",
    "nvidia.com", "amd.com", "samsung.com", "huawei.com", "sony.com",
    "docker.com", "kubernetes.io", "python.org", "npmjs.com", "pypi.org",
    # China popular sites
    "baidu.com", "qq.com", "taobao.com", "jd.com", "weibo.com",
    "bilibili.com", "douyin.com", "zhihu.com", "csdn.net", "aliyun.com",
    "tencent.com", "bytedance.com", "meituan.com", "dianping.com", "163.com",
    "sina.com.cn", "sohu.com", "xiaomi.com", "pinduoduo.com", "ctrip.com",
    "vip.com", "360.cn", "baidu.cn", "alipay.com", "tmall.com",
    "feishu.cn", "dingtalk.com", "weixin.qq.com", "music.163.com", "kuwo.cn",
    "huya.com", "douyu.com", "zhangyu.tv", "iqiyi.com", "youku.com",
    "toutiao.com", "kuaishou.com", "xiaohongshu.com", "mgtv.com", "snssdk.com",
    # DNS/Infrastructure
    "one.one.one.one", "dns.google", "quad9.net", "opendns.com",
    "akamai.com", "fastly.com", "stackpath.com", "linode.com", "digitalocean.com",
    "vultr.com", "hetzner.com", "ovhcloud.com", "namecheap.com", "godaddy.com",
]


def generate_random_subdomain(domain: str) -> str:
    """Generate a random subdomain to bypass DNS cache.

    Example: google.com -> a8f3k2x9.google.com
    """
    prefix = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
    return f"{prefix}.{domain}"


def load_from_file(filepath: str) -> list[str]:
    """Load domains from a file, auto-detecting format (plain text or dnsmasq conf)."""
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"Domain file not found: {filepath}")
    return _parse_domains_text(path.read_text(encoding="utf-8"))


def _parse_domains_text(text: str) -> list[str]:
    """Parse domain list text, auto-detecting dnsmasq conf format.

    Supports:
    - Plain text: one domain per line
    - dnsmasq conf: server=/domain/DNS_IP
    """
    domains = []
    dnsmasq_pattern = re.compile(r"^server=/([^/]+)/")

    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue

        # Try dnsmasq format first: server=/domain/DNS
        m = dnsmasq_pattern.match(line)
        if m:
            domains.append(m.group(1))
        else:
            # Plain text: one domain per line
            domains.append(line)

    return domains


def load_from_url(url: str, proxy: str | None = None) -> list[str]:
    """Load domains from a URL, auto-detecting format (plain text or dnsmasq conf)."""
    try:
        handler = urllib.request.ProxyHandler(
            {"https": proxy, "http": proxy} if proxy else {}
        )
        opener = urllib.request.build_opener(handler)
        req = urllib.request.Request(url, headers={"User-Agent": "dns-tester/0.1"})
        with opener.open(req, timeout=30) as resp:
            text = resp.read().decode("utf-8")
    except Exception as e:
        raise RuntimeError(f"Failed to fetch domains from {url}: {e}") from e

    return _parse_domains_text(text)


def load_domains(config: "TestConfig") -> list[str]:
    """Unified domain loading entry point.

    Priority: --domains > --domains-file > --domains-url > --preset > built-in defaults.
    """
    # 1. Inline domains
    if config.domains:
        return list(config.domains)

    # 2. File
    if config.domains_file:
        return load_from_file(config.domains_file)

    # 3. URL
    if config.domains_url:
        return load_from_url(config.domains_url, proxy=config.proxy)

    # 4. Preset
    if config.preset:
        url = PRESETS.get(config.preset)
        if not url:
            raise ValueError(f"Unknown preset: {config.preset}. Available: {', '.join(PRESETS.keys())}")
        return load_from_url(url, proxy=config.proxy)

    # 5. Built-in defaults
    return list(BUILTIN_DOMAINS)
