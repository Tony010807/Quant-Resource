"""研报因子挖掘中的行情控件。手动提交时才连接 Wind。"""
from datetime import date, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import streamlit as st

from initiate import task_manager as tasks
from initiate.log_view import log_view, read_log
from market_data.availability import FILES, require_cutoff
from market_data.refresh_market_data import _latest_trade_day


_STOCK_FIELDS = {
    "ADJ_CLOSE": "个股复权价格",
    "FLOAT_MV": "流通市值",
    "TOTAL_MV": "总市值",
    "SW_L1": "申万一级行业",
    "TRADE_STATUS": "交易状态",
    "UP_DOWN_LIMIT_STATUS": "涨跌停状态",
}


@st.cache_data(show_spinner=False, max_entries=8)
def _stock_field_dates(path, version):
    """分批读个股行情，按文件版本缓存每个字段最后有值的交易日。"""
    latest = {}
    with pq.ParquetFile(path) as source:
        fields = [key for key in _STOCK_FIELDS if key in source.schema_arrow.names]
        if "TRADE_DT" not in source.schema_arrow.names:
            return latest
        for batch in source.iter_batches(columns=["TRADE_DT", *fields]):
            days = pc.cast(batch.column("TRADE_DT"), pa.date32())
            for key in fields:
                values = batch.column(key)
                if key in ("SW_L1", "TRADE_STATUS"):
                    valid = pc.not_equal(pc.utf8_trim_whitespace(values), "")
                else:
                    valid = pc.is_finite(values)  # 涨跌停状态 0 也有效
                day = pc.max(pc.filter(days, valid)).as_py()
                if day and day > latest.get(key, date.min):
                    latest[key] = day
    return latest


@st.cache_data(show_spinner=False, max_entries=32)
def _details(path, modified, size):
    day = _latest_trade_day(path)
    with pq.ParquetFile(path) as source:
        rows = source.metadata.num_rows
    return (datetime.strptime(day, "%Y%m%d").date().isoformat() if day else "",
            f"{rows:,}", f"{size / 1048576:,.2f} MB" if size >= 1048576 else f"{size / 1024:,.1f} KB",
            datetime.fromtimestamp(modified / 1e9, tasks.CHINA).strftime("%Y-%m-%d %H:%M:%S"))


def details(path):
    try:
        meta = path.stat()
        return _details(path, meta.st_mtime_ns, meta.st_size)
    except (OSError, pa.ArrowException, ValueError, TypeError, AttributeError):
        return "", "—", "—", "—"


def latest_trade_day(path: Path) -> str:
    return details(path)[0]


def market_cutoff():
    """两份行情都能读到交易日才视为已就绪，和顶部概览使用同一判断。"""
    try:
        return require_cutoff(tasks.MARKET)
    except ValueError:
        return ""


def show_market_run(job):
    waiting = job["status"] == "运行中" and job["progress"].get("stage") == "market_wait"
    stage = "等待共享行情" if waiting else job["status"]
    title = f'{tasks.mode_label(job)}　·　{stage}　·　查询截止 {job["as_of"]}'
    status = {"运行中": st.info, "已完成": st.success}.get(job["status"], st.error)
    status(title)
    st.caption(tasks.timing(job))
    if waiting:
        st.caption("共享行情正被其他更新或回测使用，释放后自动继续。")
        return
    folder = job["folder"]
    live = job["status"] == "运行中"
    log_view(read_log(folder / "console.log"), f"{folder.name}.log", folder.name, live=live,
             empty="正在连接 Wind…" if live else "本次任务未写入日志。")


def market_step(job):
    """只取所选任务控制台的第一阶段，避免混入其他批次的共享行情日志。"""
    lines = []
    try:
        with (job["folder"] / "console.log").open(encoding="utf-8-sig", errors="replace") as stream:
            for line in stream:
                if line.startswith("【2/2】"):
                    break
                if lines or line.startswith("【1/2】"):
                    lines.append(line)
    except OSError:
        pass
    text = "".join(lines)
    live = job["status"] == "运行中"
    if not text:
        if not job.get("refresh"):
            return "已跳过", ""
        return ("等待中" if live else "无记录"), ""
    if "跳过" in lines[0]:
        return "已跳过", text
    if "复用" in lines[0] or "沿用" in lines[0]:
        return "已复用", text
    if "行情刷新失败" in text:
        return "失败", text
    if "两份行情刷新完成" in text or job["progress"].get("stage") in {"generation", "calculation"}:
        return "已完成", text
    if live:
        return "运行中", text
    return ("已完成" if job["status"] in {"已完成", "部分完成"} else job["status"]), text


def show_market_step(job):
    if "market_cutoff" in job:
        # 新版因子任务仅记录提交时的全局日期，旧任务仍可回看原行情日志。
        return
    if job["status"] == "运行中" and job["progress"].get("stage") == "market_wait":
        st.caption("共享行情正被其他更新或回测使用，释放后自动继续。")
        return
    status, text = market_step(job)
    if not text:
        if status == "等待中":
            st.caption("正在准备行情更新…")
        return
    name = job["folder"].name
    with st.expander(f"行情更新日志 · {status}", expanded=status in {"运行中", "失败", "已中断"},
                     key=f"market_step_{name}"):
        log_view(text, f"{name}_market.log", f"market_{name}", live=status == "运行中")


def show_market_archive():
    path = tasks.MARKET / "refresh_market_data.log"
    if path.is_file():
        archive = st.expander("全局行情更新日志 · 含历史同步记录",
                              key="market_archive", on_change="rerun")
        if archive.open:
            with archive:
                log_view(read_log(path), path.name, "all_market")


def render_market(*, running=False):
    st.caption("所有批次共享个股和沪深 300 行情。更新后，如需重算历史批次，请到「更新已有因子值」选择批次。")
    rows = []
    for title, name in FILES:
        day, count, size, modified = details(tasks.MARKET / name)
        rows.append({"行情": title, "最新交易日": day or "待更新或文件不可读", "记录数": count,
                     "文件大小": size, "更新时间（北京时间）": modified, "文件": name})
    st.markdown("**Parquet 文件汇总**")
    st.dataframe(rows, hide_index=True, width="stretch")

    path = tasks.MARKET / "basic_data.parquet"
    try:
        meta = path.stat()
        latest = _stock_field_dates(path, (meta.st_mtime_ns, meta.st_size, meta.st_ino))
    except (OSError, pa.ArrowException, ValueError, TypeError, AttributeError):
        latest = {}
    field_rows = [
        {"数据类型": title, "最新交易日": latest[key].isoformat() if key in latest else "—"}
        for key, title in _STOCK_FIELDS.items()
    ]
    st.markdown("**个股行情分项明细**")
    st.dataframe(field_rows, hide_index=True, width="stretch")

    with st.container(border=True):
        st.subheader("更新设置")
        method = st.radio("更新方式", ["自动更新（推荐）", "强制全量更新"], horizontal=True,
                          key="market_input_method")
        force_full = method == "强制全量更新"
        if force_full:
            st.warning("将从 2020 年 1 月 1 日起重新查询全部行情，耗时较长。日常更新建议选择自动更新。")
        else:
            st.caption("首次全量获取行情，之后增量同步新增记录和历史修订。旧行情缺少同步记录时，可能需要重新全量获取。")
        a, b = st.columns([2, 1], vertical_alignment="bottom")
        today = tasks.now().date()
        st.session_state.setdefault("market_input_cutoff", today)
        cutoff = a.date_input("行情查询截止日（北京时间）", min_value=date(2020, 1, 1),
                              max_value=today, key="market_input_cutoff")
        submit = b.button("开始更新行情", type="primary", width="stretch", disabled=running or not cutoff)
        if running:
            st.info("已有独立行情更新任务，请在「运行记录」中查看。")
        st.caption("全局行情截止日取两份行情最新交易日中较早的一天。已有更晚行情时保留原文件。")
        if notice := tasks.environment_notice():
            st.warning(notice)
        if submit:
            try:
                return tasks.start_market(cutoff, force_full=force_full)
            except (OSError, ValueError, RuntimeError) as exc:
                st.error(str(exc))
