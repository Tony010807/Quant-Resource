"""根据项目配置创建 Oracle Wind 引擎。"""

from configparser import ConfigParser, Error
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import URL

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "config.ini"


def create_wind_engine():
    """仅使用 config/config.ini 的 [WIND] 配置，按 Oracle SID 连接。"""
    config = ConfigParser(interpolation=None)
    try:
        with CONFIG_PATH.open(encoding="utf-8-sig") as file:
            config.read_file(file)
    except (OSError, UnicodeError, Error) as exc:
        raise ValueError(f"无法读取 Wind 配置 {CONFIG_PATH}（{type(exc).__name__}）") from None

    if "WIND" not in config:
        raise ValueError("config/config.ini 缺少 [WIND] 配置段")
    wind = config["WIND"]
    missing = [key for key in ("host", "port", "database", "user", "password") if not wind.get(key)]
    if missing:
        raise ValueError("config/config.ini 的 [WIND] 缺少配置项：" + "、".join(missing))
    try:
        port = wind.getint("port")
    except ValueError:
        raise ValueError("[WIND] 的 port 必须是整数") from None
    if not 1 <= port <= 65535:
        raise ValueError("[WIND] 的 port 必须在 1 到 65535 之间")

    url = URL.create(
        "oracle+cx_oracle", username=wind["user"], password=wind["password"],
        host=wind["host"], port=port, database=wind["database"],
    )
    return create_engine(url, pool_pre_ping=True)
