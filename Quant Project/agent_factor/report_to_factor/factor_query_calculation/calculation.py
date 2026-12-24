"""Read Oracle Wind data, calculate factors, and export factor values."""

import runpy
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import cache
from multiprocessing.util import Finalize
from time import perf_counter, time

import pandas as pd

from initiate import report_log as logfmt
from report_to_factor.factor_extraction.factor_reproducer.pipeline import redact_error
from report_to_factor.factor_extraction.extract_factors import capture_report_log
from report_to_factor.factor_extraction.generate_code.sql.sql_validator import (
    CALENDAR_DAY, CALENDAR_TABLE, WIND_START_DATE, raw_plan_mapping, sql_script, validate_raw_plan,
)
from initiate.resume_state import MANIFEST, read_json, result_file, write_json, write_result

from .factor_value_evaluator import check_factor_quality, validate_raw_factor_output, wind_dates
from .oracle import create_wind_engine
from .wind_cache import load_tables


def save_result(data, path):
    """将因子结果写入指定文件，并打印文件名和实际写入行数。"""
    rows = write_result([data], path)
    print(f"  输出文件  {path.name}  {rows:,} 行", flush=True)


def check_raw_columns(data, table, expected):
    """检查 Wind 返回的列名是否唯一且与取数方案中的字段集合一致。"""
    if data.columns.has_duplicates or set(data.columns) != set(expected):
        raise ValueError(f"{table} 的取数列与原始字段清单不一致。")


@dataclass
class ReportTiming:
    sql_seconds: float = 0.0
    python_seconds: float = 0.0
    as_of: str | None = None
    require_target: bool = False


def query_wind(sql, timing):
    """在只读事务中执行一条 SELECT，列名按小写返回。"""
    started = perf_counter()
    try:
        with worker_wind_engine().begin() as connection:
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            data = pd.read_sql_query(sql, connection)
    finally:
        timing.sql_seconds += perf_counter() - started
    return data.rename(columns=str.lower)


def load_raw_wind_data(code_dir, factor, timing):
    """从按表共享的 Wind 缓存读取该因子所需的原始表，必要时先刷新缓存。"""
    plan = factor["wind_query"]
    selects = validate_raw_plan(plan)
    sql_file = code_dir / factor["sql_file"]
    if sql_file.read_text(encoding="utf-8-sig").strip() != sql_script(selects):
        raise ValueError("SQL 文件与 Wind 原始字段清单不一致。")

    mapping = raw_plan_mapping(plan)
    # 按任务固定的观察截止日判断是否补拉，跨午夜仍沿用同一日期。
    frames = load_tables(
        mapping, query=lambda sql: query_wind(sql, timing), today=timing.as_of or today_in_china(),
        log=logfmt.cache_event,
    )
    for entry in mapping:
        check_raw_columns(frames[entry["table"]], entry["table"], entry["columns"])

    source_tables = frames.keys() - {CALENDAR_TABLE}
    if frames[CALENDAR_TABLE].empty:
        raise ValueError("Wind 交易日历查询返回 0 行。")
    if source_tables and all(frames[table].empty for table in source_tables):
        raise ValueError("Wind 原始查询均返回 0 行。")
    return frames


def today_in_china():
    """按北京时间返回今天的日期字符串，格式为 YYYY-MM-DD。"""
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


def prepare_factor_input(data, cutoff):
    """将输入中的交易日历裁剪到起始日与观察截止日之间，其余原始表保持不变。"""
    data = dict(data)
    calendar = data[CALENDAR_TABLE]
    dates = wind_dates(calendar[CALENDAR_DAY])
    data[CALENDAR_TABLE] = calendar.loc[dates.between(WIND_START_DATE, cutoff)]
    if data[CALENDAR_TABLE].empty:
        raise ValueError("缺输入：观察截止日前没有有效 A 股交易日。")
    return data


def calculate_factor(code_dir, factor, result_path, timing):
    """加载 Wind 数据并执行生成的因子函数，校验输出和数据质量后保存结果，返回质量告警。"""
    name = factor["name"]
    before_read = perf_counter()
    print("  Wind 数据读取")
    data = load_raw_wind_data(code_dir, factor, timing)
    read_secs = perf_counter() - before_read
    # 只截到观察截止日；与行情（停牌、无报价）的对齐统一由回测完成。
    cutoff = pd.Timestamp(timing.as_of or today_in_china())
    data = prepare_factor_input(data, cutoff)

    calculate = runpy.run_path(str(code_dir / factor["code_file"]))[f"compute_{name}"]
    started = perf_counter()
    try:
        result = calculate(data)
    finally:
        timing.python_seconds += perf_counter() - started
    if not isinstance(result, pd.DataFrame):
        raise TypeError("因子函数必须返回 pandas.DataFrame")
    if result.empty:
        raise ValueError("缺输入：因子未返回任何观察行。")
    result = validate_raw_factor_output(result, data[CALENDAR_TABLE][CALENDAR_DAY])
    if timing.require_target:
        # 重算时必须先确认覆盖目标日，再原子替换旧结果。首次挖掘及续跑沿用原有校验。
        latest = result["date"].max()
        if latest < cutoff:
            raise ValueError(f"因子只覆盖至 {latest:%Y-%m-%d}，未达到目标日 {cutoff:%Y-%m-%d}，保留原文件。")
    quality = check_factor_quality(result, cutoff, log=lambda *args, **kwargs: None)
    print("  [通过] 输出格式、日期与证券唯一性、交易日连续性、数值有效性")
    print(f"  计算结果  {result['instrument'].nunique():,} 个证券代码  有效 {quality['valid']:,} 行"
          f"  缺失率 {quality['missing_ratio']:.2%}  最高同值占比 {quality['modal_share']:.2%}")
    print(f"  数据读取  {read_secs:.2f} 秒（含缓存）")
    result = result.sort_values(["date", "instrument"])
    result = result.rename(columns={"date": "TRADE_DT", "instrument": "S_INFO_CODE"})
    save_result(result, result_path)
    return quality["warnings"]


@cache
def worker_wind_engine():
    """在当前子进程内创建并复用 Oracle Wind 引擎。"""
    engine_wind = create_wind_engine()
    Finalize(None, engine_wind.dispose, exitpriority=0)
    return engine_wind


TIMING_FILE = "factor_timing.json"


def record_factor_timing(data_dir, all_names, name=None, sql_seconds=0.0, python_seconds=0.0):
    """在 factor_timing.json 记下因子成功算完那次的耗时，并按全篇因子重算研报合计。

    只记成功算完的那次，新的替换旧的，不叠加；失败或中断的计算不计入。
    """
    path = data_dir / TIMING_FILE
    saved = read_json(path)
    factors = saved.get("各因子") if isinstance(saved, dict) else None
    # 只保留结构完整的旧记录，文件被改坏时从本次重新记录。
    factors = {
        item: value for item, value in (factors or {}).items()
        if isinstance(value, dict)
        and all(isinstance(value.get(key), (int, float)) for key in ("sql_seconds", "python_seconds"))
    } if isinstance(factors, dict) else {}
    if name is not None:
        factors[name] = {"sql_seconds": round(sql_seconds, 2), "python_seconds": round(python_seconds, 2)}
    factors = {item: factors[item] for item in all_names if item in factors}
    data_dir.mkdir(parents=True, exist_ok=True)
    write_json(path, {
        "研报合计": {
            "sql_seconds": round(sum(item["sql_seconds"] for item in factors.values()), 2),
            "python_seconds": round(sum(item["python_seconds"] for item in factors.values()), 2),
            "已成功算完的因子": f"{len(factors)}/{len(all_names)}",
        },
        "各因子": factors,
    })
    return path


def calculate_report_in_worker(code_dir, data_dir, factors, log_path, all_names=None, started=None,
                               *, as_of=None, require_target=False):
    """处理一篇已生成的研报，返回计算成功和失败的因子数。

    all_names 是该研报全部因子名，用于按全篇编号；其中不在 factors 里的因子已有结果、本次跳过。
    """
    all_names = list(all_names or [factor["name"] for factor in factors])
    pending = {factor["name"] for factor in factors}
    skipped = [name for name in all_names if name not in pending]
    completed = 0
    failed = 0
    run_dir = data_dir.parent.parent
    if as_of is None:
        policy = (read_json(run_dir / MANIFEST) or {}).get("factor_output", {})
        as_of = policy.get("as_of")
    timing = ReportTiming(as_of=as_of, require_target=require_target)
    current = started or time()
    failures, warnings = [], []
    try:
        metadata = read_json(run_dir / "factor_md" / code_dir.name / "factor.json")
    except OSError:
        metadata = None
    if not isinstance(metadata, dict):
        metadata = {"factors": factors}
    with capture_report_log(log_path, append=True):
        logfmt.section("四、全量因子计算")
        logfmt.event(f"观察截止日  {timing.as_of or today_in_china()}  本次待算 {len(factors)} 个")
        if skipped:
            print("  [复用] " + "、".join(skipped))
        for factor in factors:
            name = factor["name"]
            print(f"\n[因子 {all_names.index(name) + 1}/{len(all_names)}] {name}\n{logfmt.LINE}", flush=True)
            sql_before, python_before = timing.sql_seconds, timing.python_seconds
            try:
                alerts = calculate_factor(code_dir, factor, result_file(data_dir, name), timing)
            except Exception as exc:
                failures.append(name + "  " + logfmt.brief(redact_error(exc)))
                print("  [失败]", failures[-1], flush=True)
                failed += 1
            else:
                completed += 1
                warnings.extend(name + "  " + w for w in alerts)
                print(f"  Python 计算  {timing.python_seconds - python_before:.3f} 秒")
                print("  [成功]")
                try:
                    record_factor_timing(
                        data_dir, all_names, name,
                        timing.sql_seconds - sql_before, timing.python_seconds - python_before,
                    )
                except Exception as exc:
                    print(f"耗时记录未保存：{name}：{exc}", file=sys.stderr, flush=True)
        logfmt.summary(metadata, started=current, completed=completed, reused=len(skipped),
                       failures=failures, warnings=warnings)
    logfmt.event(f"[计算] {code_dir.name}  成功 {completed}  失败 {failed}  复用 {len(skipped)}")
    return completed, failed


