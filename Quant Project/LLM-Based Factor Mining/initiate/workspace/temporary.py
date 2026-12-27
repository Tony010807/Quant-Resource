# 本文件函数用途（包括类方法和内部函数）：
# temporary_environment：设置临时目录及缓存环境变量，退出时恢复环境并清理目录。
# minimal_runtime：把本次运行的 RD-Agent 工作区及日志路径指向临时目录，并关闭中间缓存。

import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def temporary_environment():
    """不保存调试文件；必要的RD-Agent工作区只在系统临时目录使用，退出即删除。"""
    with tempfile.TemporaryDirectory(prefix="rd-factor-") as scratch:
        options = {
            "WORKSPACE_PATH": str(Path(scratch) / "workspace"),
            "LOG_TRACE_PATH": str(Path(scratch) / "log"),
            "PROMPT_CACHE_PATH": ":memory:",
            "LITELLM_PROMPT_CACHE_PATH": ":memory:",
            "CACHE_WITH_PICKLE": "False",
            "USE_CHAT_CACHE": "False",
            "DUMP_CHAT_CACHE": "False",
            "USE_EMBEDDING_CACHE": "False",
            "DUMP_EMBEDDING_CACHE": "False",
        }
        previous = {key: os.environ.get(key) for key in options}
        os.environ.update(options)
        try:
            yield options
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


# Configure the environment before RD-Agent loads its module-level settings.
with temporary_environment():
    from rdagent.core.conf import RD_AGENT_SETTINGS
    from rdagent.log import rdagent_logger
    from rdagent.oai.llm_conf import LLM_SETTINGS


@contextmanager
def minimal_runtime():
    """为本次运行配置临时工作区和日志路径。"""
    with temporary_environment() as options:
        rdagent_logger.log_object = lambda *args, **kwargs: None
        rdagent_logger.other_storages = []
        rdagent_logger.set_storages_path(options["LOG_TRACE_PATH"])
        RD_AGENT_SETTINGS.workspace_path = Path(options["WORKSPACE_PATH"])
        RD_AGENT_SETTINGS.cache_with_pickle = False
        LLM_SETTINGS.prompt_cache_path = ":memory:"
        yield
