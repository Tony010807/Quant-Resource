"""行情更新、研报选择、因子计算及统一运行记录。模型和数据库仅在任务子进程中初始化。"""
import re
from pathlib import Path

import streamlit as st

from initiate import task_manager as tasks
from initiate.log_view import log_view, read_log
from initiate.resume_state import MANIFEST, RESULT_SUFFIX, normalize_report_signatures, read_json, saved_result
from market_data.availability import require_cutoff, resume_cutoff
from market_data.market_panel import market_cutoff, render_market, show_market_archive, show_market_run, show_market_step
from report_to_factor.batch_panel import render_batch_updates
from report_to_factor.batch_status import inspect_batch
from report_to_factor.log_panel import report_panel

SUMMARY = "run_summary_and_token_usage.md"
MODES = {label: mode for mode, label in tasks.MODES.items()}
STAGES = {"queued": "排队中", "starting": "启动中", "market_wait": "等待共享行情",
          "market": "更新行情", "generation": "生成与计算",
          "calculation": "取数与计算", "done": "汇总结果"}
FACTOR_METRICS = (
    ("成功计算", "completed", "本次成功算出并保存结果的因子数，不含直接复用的因子。"),
    ("计算失败", "failed", "本次因取数或计算出错而未能生成结果的因子数。排队中和计算中的因子不计入。"),
    ("复用因子值", "existing", "本次直接沿用本批次已有结果的因子数。断点续跑时，这些因子无需重算。"),
    ("缺输入跳过", "skipped", "因缺少必要输入而跳过计算的因子数。例如，生成代码时找不到匹配的 Wind 字段。"),
)
RECALC_METRICS = (
    ("成功计算", "completed", "本次重新计算成功，且结果已覆盖目标交易日的因子数。"),
    ("计算失败", "failed", "本次更新失败的因子数。原因包括缺少因子定义、代码或 SQL 文件，取数或计算出错，或结果未覆盖目标交易日。"),
    ("复用已达标因子", "skipped", "原有结果已覆盖目标交易日，本次无需重算的因子数。"),
)


def _summary(folder):
    path = folder / SUMMARY
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _tokens(text):
    match = re.search(r"^\| \*\*合计\*\* \| .*? \| .*? \| ([\d,]+) \|", text, re.MULTILINE)
    return match.group(1) if match else "暂无记录"


def _batch_info(folder, *, key):
    row = inspect_batch(folder, market_cutoff())
    count = sum(saved_result(p) for p in (folder / "factor_data").rglob("*" + RESULT_SUFFIX))
    text = _summary(folder)
    st.caption(f"实际因子值截止日 {row.day or '—'}　·　{row.status}　·　因子值文件 {count} 个　·　批次累计记录 {_tokens(text)} Token")
    if row.detail:
        st.caption(row.detail)
    a, b = st.columns(2)
    if a.button("进入回测", key=f"go_{key}", disabled=not count, width="stretch",
                help="预选此批次。进入回测后仍需手动提交。"):
        st.session_state.incoming_batch = folder.name
        st.rerun()
    if text:
        b.download_button("下载运行汇总与 Token 明细", text, file_name=f"{folder.name}_summary.md",
                          mime="text/markdown", key=f"summary_{key}", width="stretch")
        with st.expander("批次运行汇总"):
            st.markdown(text.split("## 研报 Token 用量", 1)[0].split("## 因子运行汇总（最新在前）")[-1])
            st.caption("Token 按研报记录，重复生成会替换同篇旧记录。更新已有因子值不调用模型。")


def _show_task(job):
    if job["mode"] == "market":
        show_market_run(job)
        return
    p = job["progress"]
    mode, status, batch = job["mode"], job["status"], job["batch"]
    stage = STAGES.get(p.get("stage"), "启动中") if status == "运行中" else status
    banner = {"运行中": st.info, "已完成": st.success, "部分完成": st.warning}.get(status, st.error)
    banner(f"{tasks.MODES[mode]}　·　{stage}　·　{batch or '未分配批次'}")
    if stage == "排队中":
        st.caption(f"本组第 {job['queue_position']} / {job['queue_size']} 个批次，目标交易日 {job['market_cutoff']}。前面的批次结束后自动开始。")
        return
    st.caption(tasks.timing(job))
    if p.get("total_reports"):
        done, total = p.get("generated_reports", 0), p["total_reports"]
        label = "重算研报" if mode == "recalc" else "研报生成（含复用）"
        st.progress(min(1.0, done / total), text=f"{label}　{done} / {total}")
    if p.get("batch"):
        fields = RECALC_METRICS if mode == "recalc" else FACTOR_METRICS
        for col, (label, key, description) in zip(st.columns(len(fields)), fields):
            col.metric(label, p.get(key, 0), help=description)
        st.caption(f"观察截止日 {p.get('as_of', '—')}　·　已保存代码 {p.get('saved_code', 0)} 个"
                   f"　·　计算并发上限 {job['calculation']}")
        if status == "运行中" and mode != "recalc":
            st.caption(f"批次已记录 Token 用量　{_tokens(_summary(tasks.BATCHES / batch))}")
    show_market_step(job)
    valid_batch = bool(batch and tasks.BATCH_PATTERN.fullmatch(batch))
    if valid_batch and (p.get("batch") or status != "运行中"):
        report_panel(tasks.BATCHES / batch, job)
    folder = job["folder"]
    console = st.expander("整个任务的控制台日志", expanded=status in {"失败", "已中断"} or not valid_batch,
                          key=f"console_{folder.name}", on_change="rerun")
    if console.open:
        with console:
            log_view(read_log(folder / "console.log"), f"{folder.name}_console.log", f"console_{folder.name}",
                     live=status == "运行中", empty="正在准备运行环境…" if status == "运行中" else "未写入日志。")
            st.caption(f"文件位置　Final Result/task_logs/{folder.name}/console.log")


@st.fragment(run_every=2)
def _monitor(folder):
    job = tasks.read_task(folder)
    if not job or job["status"] != "运行中":
        st.rerun()
    _show_task(job)


@st.fragment(run_every=2)
def _active_table(folders):
    rows = []
    for folder in folders:
        job = tasks.read_task(folder)
        if not job or job["status"] != "运行中":
            st.rerun()
        p = job["progress"]
        default = "更新行情" if job["mode"] == "market" else "启动中"
        count = f'{p.get("generated_reports", 0)} / {p["total_reports"]}' if p.get("total_reports") else "—"
        rows.append({"模式": tasks.mode_label(job), "批次": job["batch"] or "—",
                     "目标日期": p.get("as_of") or job.get("as_of") or job.get("market_cutoff") or "—",
                     "阶段": STAGES.get(p.get("stage"), default), "生成或重算篇数": count,
                     "启动时间（北京）": "待启动" if p.get("stage") == "queued" else job["started"][:19].replace("T", " ")})
    st.dataframe(rows, hide_index=True, width="stretch")


def _history():
    if notice := st.session_state.pop("batch_notice", None):
        st.success(notice)
    history = sorted([*tasks.history("factor"), *tasks.history("market")],
                     key=lambda item: item["folder"].name, reverse=True)
    active = [j for j in history if j["status"] == "运行中"]
    waiting = [j for j in reversed(active) if j["progress"].get("stage") == "queued"]
    running = [j for j in active if j["progress"].get("stage") != "queued"]
    active = running + waiting
    records = active + [j for j in history if j["status"] != "运行中"]
    if len(active) > 1:
        st.subheader(f"运行中 {len(running)} 个" + (f"　·　排队中 {len(waiting)} 个" if waiting else ""))
        _active_table([job["folder"] for job in active])
    folders = tasks.batches()
    if not records and not folders:
        st.info("暂无运行记录。启动任务后，可在这里查看实时进度和日志。")
        show_market_archive()
        return

    # 同一批次可以有多次续跑或重算，日志始终按任务目录区分。
    linked = {j["batch"] for j in records if j.get("batch")}
    entries = {j["folder"].name: j for j in records}
    entries.update({p.name: None for p in folders if p.name not in linked})

    def label(key):
        job = entries[key]
        if job is None:
            return f"历史批次  ·  {key}"
        start = job["started"][:19].replace("T", " ")
        status = "排队中" if job["status"] == "运行中" and job["progress"].get("stage") == "queued" else job["status"]
        return f"{start}  ·  {tasks.mode_label(job)}  ·  {status}  ·  {job.get('batch') or job.get('as_of', '')}"

    if st.session_state.get("watch_history") not in entries:
        st.session_state.pop("watch_history", None)
    selected = st.selectbox("行情与因子任务" if records else "查看批次", list(entries),
                            format_func=label, key="watch_history",
                            help="运行中的任务置顶。输入批次时间戳、模式或启动日期查找，每次提交有独立记录。")
    job = entries[selected]
    if job is None:
        batch = tasks.BATCHES / selected
        _batch_info(batch, key="history")
        report_panel(batch)
    elif job["status"] == "运行中":
        _monitor(job["folder"])
    else:
        _show_task(job)
        if job.get("batch") and any(item["batch"] == job["batch"] for item in active):
            st.caption("此批次正由其他任务处理，完成后可查看最新汇总并进入回测。")
        elif job.get("batch") and tasks.BATCHES / job["batch"] in folders:
            _batch_info(tasks.BATCHES / job["batch"], key="history")
    show_market_archive()


def _pick_reports(mode):
    files = tasks.reports()
    if not files:
        st.warning("请先将 .md 或 .markdown 研报放入项目根目录的 pdf_markdown 文件夹。")
        return []
    scope = st.radio("研报范围", ["指定研报", "全部研报"], horizontal=True, key=f"factor_input_{mode}_scope")
    if scope == "指定研报":
        files = st.multiselect("选择研报", files, format_func=lambda p: p.name,
                               placeholder="搜索研报名称，可多选", key=f"factor_input_{mode}_reports")
    return [p.relative_to(tasks.ROOT).as_posix() for p in files]


def _resume_paths(manifest):
    items = normalize_report_signatures(manifest.get("signature", {}).get("reports"))
    if not items:
        st.warning("旧批次没有研报清单，请按首次运行的范围和顺序选择原始研报。")
        return _pick_reports("resume")
    paths = [item.get("path") for item in items if isinstance(item, dict)]
    if len(paths) != len(items) or not all(isinstance(p, str) and p for p in paths):
        st.error("原批次的研报清单不完整，无法自动续跑。")
        return []
    missing = [p for p in paths if Path(p).is_absolute() or ".." in Path(p).parts or not (tasks.ROOT / p).is_file()]
    if missing:
        st.error(f"原批次有 {len(missing)} 篇研报未在项目内找到。请恢复原文件后再试。")
        st.code("\n".join(missing[:10]), language=None)
        return []
    with st.expander(f"已恢复原批次的 {len(paths)} 篇研报"):
        st.text("\n".join(paths))
    return paths


def _form(mode, busy, cutoff):
    folder = None
    occupied = False
    as_of = cutoff
    if mode == "new":
        paths = _pick_reports(mode)
    else:
        folders = tasks.batches()
        if not folders:
            st.info("暂无可选批次，请先新建批次。")
            return
        key = "factor_input_resume_batch"
        if st.session_state.get(key) not in folders:
            st.session_state[key] = next((p for p in folders if p.name not in busy), folders[0])
        folder = st.selectbox("因子批次", folders, key=key,
                              format_func=lambda p: p.name + ("  ·  运行中" if p.name in busy else ""),
                              help="输入时间戳搜索。不同批次可以并行，同一批次一次只执行一个任务。")
        occupied = folder.name in busy
        if occupied:
            st.info("该批次已提交。可以选择其他批次，或在「运行记录」查看进度。")
        try:
            manifest = read_json(folder / MANIFEST) or {}
            as_of = resume_cutoff(folder, manifest)
        except (OSError, AttributeError, TypeError, ValueError):
            st.error("无法读取批次原观察截止日，请检查 run.json。")
            return
        paths = _resume_paths(manifest)
        st.caption("沿用原观察截止日，补做未完成的研报和缺失的因子值。要更新到最新行情，请使用「更新已有因子值」。")
        if as_of > cutoff:
            st.warning("原批次观察截止日晚于全局行情，续跑仍沿用原日期。回测前请核对行情覆盖范围。")
    if notice := tasks.environment_notice(generation=True):
        st.warning(notice)
    gen_key, calc_key = f"factor_input_{mode}_generation", f"factor_input_{mode}_calculation"
    st.session_state.setdefault(gen_key, 10)
    st.session_state.setdefault(calc_key, 10)
    a, b = st.columns(2)
    generation = a.number_input("生成并发数", 1, 10, key=gen_key)
    calculation = b.number_input("计算并发数", 1, 10, key=calc_key)
    st.caption(f"已选 {len(paths)} 篇研报　·　观察截止日 {as_of}")
    if paths:
        st.caption("挖掘研报会调用模型并消耗 Token。续跑时复用已完成的生成结果。")
    if busy:
        st.caption("并发数按任务分别设置，多批次同时运行时会叠加。")
    label = "开始挖掘并计算" if mode == "new" else "开始续跑"
    if st.button(label, type="primary", width="stretch", disabled=occupied or not paths):
        try:
            return tasks.start_factor(mode, paths=paths, batch=folder.name if folder else None,
                                      generation=generation, calculation=calculation, cutoff=cutoff)
        except (OSError, RuntimeError, ValueError) as exc:
            st.error(str(exc))


def _open_market():
    st.session_state.factor_input_mode = tasks.MODES["market"]


def render_factor(active):
    st.title("研报因子挖掘")
    # 只有明确提交成功才自动打开这一次的运行记录。其他刷新不改变当前操作页。
    if target := st.session_state.pop("submitted_task", None):
        st.session_state.factor_input_mode = "运行记录"
        st.session_state.watch_history = target
    if st.session_state.get("factor_input_mode") == "仅更新行情":
        _open_market()
    st.session_state.setdefault("factor_input_mode", tasks.MODES["new"])
    action = st.radio("运行模式", [*MODES, "运行记录"], horizontal=True, key="factor_input_mode")
    if action == "运行记录":
        _history()
        return
    mode = MODES[action]
    if mode == "market":
        submitted = render_market(running=any(job["mode"] == "market" for job in active))
    else:
        try:
            cutoff = require_cutoff(tasks.MARKET)
        except ValueError as exc:
            st.warning(str(exc))
            st.button("前往行情更新", on_click=_open_market, type="primary")
            if mode != "recalc":
                return
            cutoff = ""
        if cutoff:
            st.caption(f"全局行情截止日 {cutoff}　·　行情由「行情更新」统一维护。因子计算所需的 Wind 原始表仍按需取数。")
        with st.container(border=True):
            if mode == "recalc":
                submitted = render_batch_updates(cutoff, active)
            else:
                busy = {job["batch"] for job in active if job.get("batch")}
                submitted = _form(mode, busy, cutoff)
    if submitted:
        st.session_state.submitted_task = submitted.name
        st.rerun()
