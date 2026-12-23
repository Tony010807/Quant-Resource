"""结果管理层：保存单因子与批次结果，按批次替换并在失败时回滚。"""
import csv
import sys
import traceback
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from .factor_evaluate import FACTOR_SCOPE, PORTFOLIO_COLUMNS, SUMMARY_COLUMNS
from .factor_portfolio import LONG_SHORT


FACTOR_FILES = ("metric_summary.csv", "ic_summary.csv", "return_curve.png", "ic_analysis.png")
IC_PREFIXES = ("spearman_", "pearson_")


class _Tee:
    """将同一份输出同时写到终端和本次运行的日志。"""

    def __init__(self, terminal, log):
        """保存终端和日志文件两个输出目标。"""
        self.terminal = terminal
        self.log = log

    def write(self, text):
        """将同一段文本写入日志和终端，返回终端写入的字符数。"""
        self.log.write(text)
        return self.terminal.write(text)

    def flush(self):
        """刷新日志文件与终端的输出缓冲区。"""
        self.log.flush()
        self.terminal.flush()


@contextmanager
def backtest_log(destination):
    """主进程统一记录进度及各工作进程返回的输出，独立于结果发布。"""
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / "backtest.log"
    with path.open("w", encoding="utf-8", buffering=1) as log:
        with redirect_stdout(_Tee(sys.stdout, log)), redirect_stderr(_Tee(sys.stderr, log)):
            print(f"回测日志：{path}", flush=True)
            try:
                yield
            except (Exception, KeyboardInterrupt):
                traceback.print_exc(file=log)
                raise


def write_summary_csv(summary, path):
    """Write empty CSV fields for missing metrics, including IC on portfolio rows."""
    rows = summary.astype(object)
    rows = rows.where(rows.notna(), None)
    portfolio_rows = rows["scope"].isin(["group", LONG_SHORT])
    rows.loc[portfolio_rows, rows.columns.str.startswith(IC_PREFIXES)] = None
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(rows.columns)
        writer.writerows(rows.itertuples(index=False, name=None))


def report_folder(relative):
    """从因子文件的相对路径提取所属研报目录名。"""
    parts = relative.parent.parts
    for i in range(len(parts) - 3, -1, -1):
        if parts[i] == parts[i + 2] == "factor_data":
            return parts[i + 1]
    return relative.parent.name or "未分组研报"


@contextmanager
def stage_factor_output(output, summary, ic_summary):
    """图表和表格都生成后再替换原文件。"""
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".f_", dir=output.parent) as staging_dir:
        staging = Path(staging_dir)
        metrics = summary.loc[summary.scope != FACTOR_SCOPE].drop(columns=list(ic_summary))
        write_summary_csv(metrics, staging / "metric_summary.csv")
        ic_columns = ["factor", "period", "direction", "position_time", "split_date", "start_date", "end_date",
                      "trading_days", "validation_status", *ic_summary]
        summary.loc[summary["scope"].eq(FACTOR_SCOPE), ic_columns].to_csv(
            staging / "ic_summary.csv", index=False, encoding="utf-8",
        )
        yield staging
        for filename in FACTOR_FILES:
            (staging / filename).replace(output / filename)



def save_batch_results(jobs, results, output_dir, published_dir):
    """按任务顺序保存状态和指标汇总，返回成功、跳过和失败的因子数。"""
    statuses, summaries = [], []
    for (_, relative, location, name, _), (status, detail, summary, data_end, _) in zip(jobs, results):
        report = location.parent.name or report_folder(relative)
        if status == "success":
            summaries.append(summary.assign(
                source_file=relative.as_posix(), report=report, data_end=data_end,
            ))
        statuses.append({
            "source_file": relative.as_posix(), "report": report, "factor": name, "status": status,
            "reason": detail, "data_end": data_end,
            "output_dir": str(published_dir / location) if status == "success" else "",
        })
    latest = max((item["data_end"] for item in statuses), default="")
    stale = [item for item in statuses if item["data_end"] and item["data_end"] < latest]
    if stale:
        print(
            f"注意：{len(stale)} 个因子的最后有效信号日早于本批次最晚信号日 {latest}，"
            "见 batch_status.csv 的 data_end 列。",
            flush=True,
        )
    with TemporaryDirectory(dir=output_dir) as temp:
        staging = Path(temp)
        summary = pd.concat(summaries, ignore_index=True) if summaries else pd.DataFrame(
            columns=[*SUMMARY_COLUMNS, "source_file", "report", "data_end"],
        )
        pd.DataFrame(statuses).to_csv(staging / "batch_status.csv", index=False)
        write_summary_csv(summary, staging / "batch_summary.csv")
        for filename in ("batch_status.csv", "batch_summary.csv"):
            (staging / filename).replace(output_dir / filename)
    skipped = sum(item["status"] == "skipped" for item in statuses)
    failed = len(jobs) - len(summaries) - skipped
    return len(summaries), skipped, failed



def write_overview(folder):
    """按来源文件关联同名因子，仅展示本次可用的已发布结果。"""
    status = pd.read_csv(folder / "batch_status.csv", dtype=str, keep_default_na=False)
    table = pd.read_csv(folder / "batch_summary.csv", dtype=str, keep_default_na=False)
    groups = {key: frame for key, frame in table.groupby("source_file")}
    records = []
    for item in status.itertuples(index=False):
        row = {"因子": item.factor, "状态": item.status, "研报ID": item.report,
               "最后信号日": item.data_end, "原因": item.reason, "结果路径": item.output_dir}
        records.append(row)
        if item.status != "success" or item.source_file not in groups:
            continue
        data = groups[item.source_file]
        first = data.iloc[0]
        row.update(持有期交易日=first.get("position_time"), 方向=first.get("direction"), 分界日期=first.get("split_date"),
                   验证状态=first.get("validation_status"))
        for entry in data.to_dict("records"):
            prefix = (entry.get("period") or "Full") + "_"
            if entry["scope"] == LONG_SHORT:
                for key, label in zip(PORTFOLIO_COLUMNS, ("多空累计","多空年化","年化波动","夏普","Calmar","最大回撤")):
                    row[prefix + label] = entry[key]
                for key, label in (("start_date","开始"), ("end_date","结束"), ("trading_days","交易日数")):
                    row[prefix + label] = entry.get(key)
            elif entry["scope"] == FACTOR_SCOPE:
                for key, label in (("raw_rank_ic","原始RankIC"), ("spearman_ic_mean","RankIC"),
                                   ("spearman_icir","日ICIR"), ("spearman_ic_days","IC天数"),
                                   ("spearman_ic_positive_ratio","IC为正占比")):
                    row[prefix + label] = entry.get(key)
            elif entry["scope"] == "group":
                row[prefix + entry["group"] + "年化"] = entry["anl_return"]
        if row.get("IS_RankIC") and row.get("OOS_RankIC"):
            row["IC方向一致"] = "是" if float(row["IS_RankIC"]) * float(row["OOS_RankIC"]) > 0 else "否"
    frame = pd.DataFrame(records)
    if "Full_多空年化" in frame:
        frame = frame.sort_values("Full_多空年化", key=lambda x: pd.to_numeric(x, errors="coerce"), ascending=False)
    frame.to_csv(folder / "因子汇总.csv", index=False, encoding="utf-8-sig")


def publish_output(staged, destination, *, flat=False):
    """仅输出当前批次的结果。写入失败时恢复原文件。"""
    statuses = pd.read_csv(staged / "batch_status.csv", dtype=str, keep_default_na=False)
    successful = statuses.loc[statuses["status"].eq("success"), "report"]
    write_overview(staged)
    tables = ["batch_status.csv", "batch_summary.csv", "因子汇总.csv"]
    # 以实际输出目录为准，因子名不包含同名编号。
    current = [Path(row.output_dir).relative_to(destination) / name
               for row in statuses.itertuples() if row.status == "success"
               for name in FACTOR_FILES]
    current.extend(map(Path, tables))
    lock = destination.with_name(f".{destination.name}.publish_lock")
    lock.mkdir()
    backup = staged.with_name(f".{staged.name}.previous_output")
    moved_previous, installed = [], []
    try:
        backup.mkdir()
        destination.mkdir(exist_ok=True)
        # 只替换程序生成的文件，保留用户放在目录里的其他内容。
        pattern = "*/*" if flat else "*/*/*"
        previous = [p.relative_to(destination) for p in destination.glob(pattern)
                    if p.name in FACTOR_FILES and p.is_file()
                    and not p.parent.is_symlink() and not p.parent.parent.is_symlink()]
        previous.extend(Path(name) for name in tables if (destination / name).is_file())
        for name in previous:
            (backup / name).parent.mkdir(parents=True, exist_ok=True)
            (destination / name).rename(backup / name)
            moved_previous.append(name)
        for name in current:
            target = destination / name
            if not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError(f"结果路径超出批次目录：{name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            (staged / name).rename(target)
            installed.append(name)
    except (Exception, KeyboardInterrupt):
        for name in reversed(installed):
            (destination / name).rename(staged / name)
        for name in reversed(moved_previous):
            (backup / name).rename(destination / name)
        raise
    finally:
        lock.rmdir()
    # 移除已无结果的空因子目录和空研报目录。
    folders = {name.parent for name in previous if len(name.parts) > 1}
    for folder in [*folders, *{path.parent for path in folders if len(path.parts) > 1}]:
        try:
            (destination / folder).rmdir()
        except OSError:
            pass
    print(f"回测覆盖 {statuses.report.nunique()} 篇研报，其中 {successful.nunique()} 篇有成功因子。结果：{destination}")
