# 本文件函数用途（包括类方法和内部函数）：
# open_model_service：初始化当前进程的模型服务，退出时释放连接。
# open_pipeline：为独立提取准备模型服务和首篇研报的生成流程。
# initialize_runtime：解析 Markdown 输入和输出参数，初始化模型服务与提取流程，退出时释放连接。

"""运行初始化配置：临时环境、参数、输入输出路径和模型服务。

minimal_runtime() 管理 RD-Agent 临时工作区。
initialize_runtime() 准备运行资源，并在退出时关闭模型连接。
总流程 main() 位于 report_to_factor/main.py。
"""

import sys

sys.dont_write_bytecode = True  # 不生成__pycache__或.pyc
import argparse
from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv
from report_to_factor.factor_extraction.factor_reproducer.pipeline import Pipeline

from .model_service.llm_config import get_llm_config
from .model_service.network_runtime import configure_network
from .resume_state import resolve_report_path

ROOT = Path(__file__).resolve().parent.parent


@contextmanager
def open_model_service(parser=None):
    """为当前进程准备模型服务，单篇研报的生成流程由调用方创建。"""
    try:
        get_llm_config()
    except ValueError as exc:
        if parser is not None:
            parser.error(str(exc))
        raise

    # RD-Agent 在导入时读取流式、重试、温度等运行参数。
    load_dotenv(Path(__file__).with_name(".env"))
    configure_network()
    from .workspace.temporary import minimal_runtime

    with minimal_runtime():
        from .model_service.rd_bridge import RDService

        service = RDService()
        try:
            yield service
        finally:
            service.close()


@contextmanager
def open_pipeline(parser=None):
    """为独立提取准备模型服务和首篇研报的生成流程。"""
    with open_model_service(parser) as service:
        yield service, Pipeline(service)


@contextmanager
def initialize_runtime(argv=None):
    """准备运行资源，并在结束或异常时释放连接。"""
    parser = argparse.ArgumentParser(
        description="用 RD-Agent 提取或构造因子，生成配套的 Wind SQL 和 Python"
    )
    parser.add_argument(
        "--md", type=Path, help="单个 .md/.markdown 文件。默认处理项目根目录的 pdf_markdown"
    )
    parser.add_argument(
        "--out", type=Path, help="输出根目录；默认保存到 report_to_factor/factor_extraction/result/当前时间/"
    )
    parser.add_argument("--report-folders", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.report_folders and args.out is None:
        parser.error("--report-folders 需要指定 --out。")
    markdown_dir = ROOT / "pdf_markdown"
    if args.md is not None:
        args.md = resolve_report_path(ROOT, args.md)
    if not args.md and not markdown_dir.is_dir():
        parser.error(f"找不到研报目录 {markdown_dir}，请创建该目录或使用 --md。")
    paths = (
        [args.md]
        if args.md
        else sorted(
            p
            for p in markdown_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".md", ".markdown"}
        )
    )
    if args.md and (not args.md.is_file() or args.md.suffix.lower() not in {".md", ".markdown"}):
        parser.error("--md 需要指向一个存在的 .md 或 .markdown 文件。")
    if not paths:
        parser.error("pdf_markdown 目录中没有 Markdown 文件。")
    root = args.out or ROOT / "report_to_factor" / "factor_extraction" / "result"
    if root.exists() and (not root.is_dir() or (args.out and any(root.iterdir()))):
        parser.error("输出根目录非空，请选择新的--out。")
    with open_pipeline(parser) as (service, pipeline):
        yield args, service, pipeline, paths, root


