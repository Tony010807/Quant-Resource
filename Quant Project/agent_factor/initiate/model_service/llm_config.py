"""从项目配置读取模型，在同一批次的生成进程中复用同一份参数。"""

import os
from configparser import ConfigParser, Error
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "config.ini"
INTERNAL_HTTP_GATEWAY = ""


@dataclass(frozen=True)
class LLMConfig:
    url: str
    key: str = field(repr=False)
    model: str


def gateway_host(url):
    """网关地址会进入复现信息，认证信息只允许放在 key 中。"""
    try:
        parts = urlsplit(url)
        # HTTP 只放行指定内网网关，不能把密钥发给任意 HTTP 地址。
        allowed = parts.scheme == "https" or url.removesuffix("/") == INTERNAL_HTTP_GATEWAY
        if (allowed and parts.hostname and parts.username is None
                and not parts.query and not parts.fragment and parts.port != 0
                and not any(c.isspace() for c in url)):
            return parts.hostname
    except ValueError:
        pass
    raise ValueError(
        "config/config.ini 的 [LLM] url 仅支持 HTTPS 或指定的内网 HTTP 网关，"
        "地址中不能包含用户名、密码、查询参数或片段。"
    )


def load_llm_config():
    """只读取 [LLM]，解析错误不输出可能包含密钥的原文。"""
    config = ConfigParser(interpolation=None)
    try:
        with CONFIG_PATH.open(encoding="utf-8-sig") as file:
            config.read_file(file)
    except (OSError, UnicodeError, Error) as exc:
        raise ValueError(f"无法读取模型配置 {CONFIG_PATH}（{type(exc).__name__}）") from None

    if "LLM" not in config:
        raise ValueError("config/config.ini 缺少 [LLM] 配置段")
    llm = config["LLM"]
    missing = [name for name in ("url", "key", "ds_flash_model") if not llm.get(name, "").strip()]
    if missing:
        raise ValueError("config/config.ini 的 [LLM] 缺少配置项：" + "、".join(missing))
    gateway_host(llm["url"])
    model = llm["ds_flash_model"].removeprefix("openai/").strip()
    if not model or any(c.isspace() for c in model):
        raise ValueError("config/config.ini 的 [LLM] ds_flash_model 需要有效的模型名。")
    return LLMConfig(url=llm["url"], key=llm["key"], model=f"openai/{model}")


_worker_config = None


def init_llm_worker(config):
    """由生成池启动时传入，避免不同进程在批次中途读到不同版本。"""
    global _worker_config
    _worker_config = config


def get_llm_config():
    """独立提取没有进程池，在首次使用时读取。"""
    if _worker_config is None:
        init_llm_worker(load_llm_config())
    return _worker_config


def redact_secrets(detail):
    """遮盖当前网关密钥和环境中的敏感值，纯计算进程无需加载模型配置。"""
    if _worker_config is not None:
        detail = detail.replace(_worker_config.key, "[hidden]")
    for name, value in os.environ.items():
        if len(value) > 8 and any(word in name.upper() for word in ("KEY", "TOKEN", "PASSWORD", "SECRET")):
            detail = detail.replace(value, "[hidden]")
    return detail
