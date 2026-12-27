# 本文件函数用途（包括类方法和内部函数）：
# configure_network：在导入 RD-Agent/LiteLLM 前启用本地模型信息和随包分词缓存。
# configure_tokenizer_cache：校验随包分词数据，避免统计 Token 时访问外网。
# GatewayNetworkBackend.__init__：记录网关域名，初始化公共 DNS 地址缓存、过期时间和连接回退状态。
# GatewayNetworkBackend._resolve_public：优先复用未过期地址，否则依次查询公共 DNS，仅保留公共 IPv4 并按 TTL 缓存。
# GatewayNetworkBackend.connect_tcp：网关优先走系统解析路径，TCP 失败后尝试公共地址；其他主机使用默认连接。
# create_gateway_client：创建忽略环境及系统代理的直连客户端。

"""程序独立直连；不修改 macOS 代理、VPN、hosts 或全局 socket。"""

import hashlib
import ipaddress
import os
import ssl
import time
import warnings
from pathlib import Path

import certifi
import httpcore
import httpx

from .llm_config import gateway_host
from .token_usage import capture_gateway_usage


GATEWAY_TIMEOUT = httpx.Timeout(180, connect=20)


def configure_network():
    """在导入模型客户端前启用本地模型费用表并配置分词器缓存。"""
    # Must run before LiteLLM's import-time model cost map initialization.
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    configure_tokenizer_cache()


def configure_tokenizer_cache():
    """使用随 Windows 包分发的分词数据；缺失或损坏时立即提示，避免联网等待。"""
    runtime = Path(__file__).resolve().parents[2] / "windows_runtime"
    if not runtime.is_dir():
        raise RuntimeError(f"Windows 运行时目录不存在：{runtime}。请复制完整 windows_runtime 目录。")
    cache = runtime / "tiktoken_cache"
    hashes = {
        "cl100k_base": "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
        "o200k_base": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
    }
    for name, expected in hashes.items():
        url = f"https://openaipublic.blob.core.windows.net/encodings/{name}.tiktoken"
        target = cache / hashlib.sha1(url.encode()).hexdigest()
        if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            raise RuntimeError(
                f"本地分词文件缺失或损坏：{target}。请重新复制完整 windows_runtime/tiktoken_cache 目录。"
            )
    os.environ["TIKTOKEN_CACHE_DIR"] = str(cache)
    # LiteLLM overwrites TIKTOKEN_CACHE_DIR during lazy tokenizer import unless
    # its own CUSTOM_TIKTOKEN_CACHE_DIR is also set. Use the validated files.
    os.environ["CUSTOM_TIKTOKEN_CACHE_DIR"] = str(cache)


class GatewayNetworkBackend(httpcore.SyncBackend):
    """先走系统 DNS；TCP 失败时只为指定网关解析公共 IPv4 地址。"""

    def __init__(self, gateway_host):
        """保存网关主机名并初始化网络连接及地址缓存状态。"""
        self.gateway_host = gateway_host
        self._addresses = []
        self._expires = 0
        self._public_until = 0

    def _resolve_public(self):
        """复用未过期的地址，或通过公共 DNS 重新解析网关主机名。"""
        if self._addresses and time.monotonic() < self._expires:
            return self._addresses
        # DNS requests contain only the hostname, never company credentials/prompts.
        for endpoint in ("https://dns.alidns.com/resolve", "https://doh.pub/dns-query"):
            try:
                with httpx.Client(trust_env=False, timeout=5) as resolver:
                    response = resolver.get(
                        endpoint,
                        params={"name": self.gateway_host, "type": "A"},
                        headers={"Accept": "application/dns-json"},
                    )
                    response.raise_for_status()
                    data = response.json()
                if data.get("Status") != 0:
                    continue
                answers = [
                    item
                    for item in data.get("Answer", [])
                    if item.get("type") == 1
                    and ipaddress.IPv4Address(item["data"]).is_global
                ]
                if answers:
                    self._addresses = [item["data"] for item in answers]
                    ttl = min(max(int(item.get("TTL", 60)), 1) for item in answers)
                    self._expires = time.monotonic() + min(ttl, 300)
                    return self._addresses
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                continue
        raise httpcore.ConnectError(
            "公司网关直连失败，公共 DNS 也未返回可用地址。"
            "请检查当前网络是否允许访问公司模型网关。"
        )

    def connect_tcp(
        self, host, port, timeout=None, local_address=None, socket_options=None
    ):
        """建立 TCP 连接，在网关直连失败时尝试公共 DNS 解析得到的地址。"""
        options = {"local_address": local_address, "socket_options": socket_options}
        if host != self.gateway_host:
            return super().connect_tcp(host, port, timeout=timeout, **options)
        if time.monotonic() >= self._public_until:
            try:
                return super().connect_tcp(
                    host, port, timeout=min(timeout or 5, 5), **options
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout):
                warnings.warn(
                    "网关系统 DNS 路径无法连接，尝试公共 DNS 直连（保持 TLS 证书校验）。",
                    RuntimeWarning,
                )
        for address in self._resolve_public():
            try:
                stream = super().connect_tcp(address, port, timeout=timeout, **options)
                self._public_until = self._expires
                # httpcore still performs TLS with the original request hostname.
                return stream
            except (httpcore.ConnectError, httpcore.ConnectTimeout):
                continue
        raise httpcore.ConnectError(
            "公司模型网关的系统地址和公共地址均无法直连；请检查网络或网关访问权限。"
        )


def create_gateway_client(base_url):
    """根据网关地址配置传输层和超时时间，创建不读取环境代理的 HTTP 客户端。"""
    host = gateway_host(base_url)
    # IP 地址直接连接，失败时不把内网地址发给公共 DNS。
    try:
        ipaddress.ip_address(host)
    except ValueError:
        backend = GatewayNetworkBackend(host)
    else:
        backend = httpcore.SyncBackend()
    transport = httpx.HTTPTransport(trust_env=False)
    # HTTPX has no public network_backend constructor argument. Replace its pool
    # using httpcore's supported backend extension; keep TLS defaults verified.
    transport._pool.close()
    transport._pool = httpcore.ConnectionPool(
        ssl_context=ssl.create_default_context(cafile=certifi.where()),
        network_backend=backend,
        max_keepalive_connections=0,
    )
    return httpx.Client(
        transport=transport,
        trust_env=False,
        timeout=GATEWAY_TIMEOUT,
        event_hooks={"response": [capture_gateway_usage]},
    )
