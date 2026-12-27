"""按任务查看逐篇研报日志。展开明细时兼容旧任务的日志快照。"""
from collections import Counter
from datetime import datetime
from pathlib import Path

import streamlit as st

from initiate.log_view import log_view, read_log
from initiate.resume_state import read_json
from report_to_factor.legacy_logs import legacy_states, task_counts

ACTIVE = ("生成中", "计算中")
QUEUED = ("等待中", "待计算")
ORDER = (*ACTIVE, "已完成", "部分完成", "失败", "待计算", "等待中", "已复用",
         "无可用因子", "已跳过", "已中断", "状态未知")
RESULT_LABELS = {
    "已完成": "🟢 全部成功", "部分完成": "🟠 部分成功", "失败": "🔴 失败",
    "已复用": "🔵 全部复用", "无可用因子": "⚪ 无可用因子",
}
COUNT_HELP = {
    "生成成功": "本篇已保存的因子代码数。续跑时包含沿用的代码。",
    "生成失败": "生成阶段记录的错误数，包含代码生成、校验等环节的错误。",
    "生成跳过": "因字段无法匹配等原因跳过的因子数，单独统计。",
    "计算成功": "本次成功算出因子值的数量，不含复用。",
    "计算失败": "本次取数或计算失败的数量。更新已有因子值时包括缺少文件或未达到目标日期的因子。",
    "复用": "本次直接沿用已有因子值的数量。",
    "可用因子": "计算成功与复用的合计，每个因子只计一次。",
}
ATTENTION_DESCRIPTIONS = {
    "部分完成": "已有可用因子值，但部分步骤出错。",
    "失败": "生成或计算出错，本次没有可用因子值。",
    "已跳过": "本次未处理这篇研报。",
    "已中断": "任务提前停止，本篇未能完成。",
    "状态未知": "现有日志和记录不足以判断结果。",
}
FILTER_GROUPS = {
    "等待中": QUEUED,
    "运行中": ACTIVE,
    "已完成": ("已完成", "已复用"),
    "无可用因子": ("无可用因子",),
    "需要关注": tuple(ATTENTION_DESCRIPTIONS),
}
FILTERS = ("全部", *FILTER_GROUPS)
FILTER_DESCRIPTIONS = {
    "全部": "本次任务的所有研报。",
    "等待中": "尚未开始，或代码已生成，正排队待计算。",
    "运行中": "正在生成因子代码（生成中）或计算因子值（计算中）。",
    "已完成": "已成功算出因子值，或已复用历史结果。",
    "无可用因子": "挖掘正常结束，未找到可计算的因子。",
    "需要关注": "部分完成、失败、已跳过、已中断或状态未知。选中研报查看详情。",
}
FILTER_HELP = "  \n".join(f"**{name}**　{FILTER_DESCRIPTIONS[name]}" for name in FILTERS)


def _states(batch, job):
    live = bool(job and job["status"] == "运行中")
    try:
        index = read_json(job["folder"] / "report_states.json") if job else None
    except OSError:
        index = None
    if not isinstance(index, dict):
        return legacy_states(batch, running=live), False

    rows = {name: row for name, row in index.items()
            if name and Path(name).name == name and isinstance(row, dict) and "status" in row}
    # 不能用已提交的 Future 数量当运行数。标记在子进程实际取得工作后才会出现。
    for marker in (job["folder"] / "active").glob("*.txt"):
        row = rows.get(marker.stem)
        if row and row["status"] in QUEUED:
            phase = read_log(marker).strip()
            if phase in ACTIVE:
                row.update(status=phase, detail="")
    if not live:
        for row in rows.values():
            if row["status"] in ACTIVE + QUEUED:
                row.update(status="已中断", detail="任务已停止，未记录本篇的最终结果")
    return rows, True


def _report_text(batch, job, name, status):
    path = batch / "log" / f"{name}.log"
    if status == "等待中":
        return "", "尚未开始处理这篇研报。"
    if job:
        snapshot = job["folder"] / "report_logs" / path.name
        if snapshot.is_file():
            return read_log(snapshot), "本篇未写入日志。"
        if status == "已跳过":
            return "", "本次未执行，无新增日志。"
        if status == "生成中" and job["mode"] == "resume":
            # 旧文件要到模型初始化后才被重写，不能误作本次生成的输出。
            try:
                if path.stat().st_mtime < datetime.fromisoformat(job["started"]).timestamp():
                    return "", "正在初始化，等待本次研报写入日志。"
            except OSError:
                pass
        if job.get("ended") and path.is_file():
            try:
                if path.stat().st_mtime >= datetime.fromisoformat(job["ended"]).timestamp() + 1:
                    return "", "此任务没有独立快照，批次日志已被后续任务更新。"
            except OSError:
                pass
    empty = "等待本篇写入日志…" if status in ACTIVE + QUEUED else "未找到本篇日志。"
    return read_log(path), empty


def _result_row(name, row, job):
    counts = task_counts(row, job["folder"] / "report_logs" / f"{name}.log", job["mode"]) if job else row
    done, reused = counts.get("calculated"), counts.get("reused")
    return {
        "研报": row.get("title") or name,
        "最终状态": RESULT_LABELS.get(row["status"], row["status"]),
        "生成成功": counts.get("generated"),
        "生成失败": counts.get("generation_failed"),
        "生成跳过": counts.get("generation_skipped"),
        "计算成功": done,
        "计算失败": counts.get("calculation_failed"),
        "复用": reused,
        "可用因子": done + reused if done is not None and reused is not None else None,
    }


def report_panel(batch, job=None):
    rows, tracked = _states(batch, job)
    if not rows:
        st.caption("尚无逐篇研报记录。")
        return
    live = bool(job and job["status"] == "运行中")
    scope = job["folder"].name if job else batch.name
    st.subheader("逐篇研报日志")
    counts = Counter(row["status"] for row in rows.values())
    summary = "　·　".join(f"{s} {counts[s]}" for s in ORDER if counts[s])
    st.caption(f"共 {len(rows)} 篇　·　{summary}")
    if not tracked:
        st.caption("旧批次按现有日志和元数据推断状态，显示批次保留的最新内容。")
    if live:
        st.caption("每 2 秒刷新。选中一篇后可持续跟踪，也可以切换查看已结束的研报。")

    left, right = st.columns([1, 3])
    filter_key = f"watch_filter_{scope}"
    # 页面热更新时，把旧版单项筛选迁移到对应分组，保留正在查看的研报。
    previous = st.session_state.get(filter_key, "全部")
    if previous not in FILTERS:
        group = next((key for key, states in FILTER_GROUPS.items() if previous in states), "全部")
        st.session_state[filter_key] = group
        old_selection = st.session_state.get(f"watch_report_{scope}_{previous}")
        if old_selection in rows:
            st.session_state[f"watch_report_{scope}_{group}"] = old_selection
    choice = left.selectbox("按状态筛选", FILTERS, key=filter_key, help=FILTER_HELP)
    allowed = FILTER_GROUPS.get(choice)
    matches = [name for name, row in rows.items() if allowed is None or row["status"] in allowed]
    rank = {status: i for i, status in enumerate(ORDER)}
    matches.sort(key=lambda name: rank.get(rows[name]["status"], len(ORDER)))

    # 选中后即使生成转计算或已完成，也不要在刷新时自动切换到别的研报。
    picker = f"watch_report_{scope}_{choice}"
    selected = st.session_state.get(picker)
    pinned = selected in rows and selected not in matches
    if pinned:
        matches.insert(0, selected)
    if not matches:
        right.caption("当前筛选条件下暂无研报。")
        return

    def label(name):
        row = rows[name]
        return f"{row['status']}  ·  {row.get('title') or name}"

    report_help = "输入研报名称或编号查找。每篇研报的名称前会显示具体状态。"
    if choice == "需要关注":
        report_help += "".join(f"  \n**{s}**　{desc}" for s, desc in ATTENTION_DESCRIPTIONS.items())
    name = right.selectbox("选择研报", matches, format_func=label, key=picker, help=report_help)
    row = rows[name]
    status = row["status"]
    if pinned:
        st.caption(f"所选研报已变为「{status}」，继续保留在当前视图。")
    if row.get("detail"):
        st.caption(row["detail"])
    if status in {"已跳过", "已复用"} and tracked and (job["folder"] / "report_logs" / f"{name}.log").is_file():
        st.caption("本次没有新增计算日志，以下是批次此前保存的内容。")
    text, empty = _report_text(batch, job if tracked else None, name, status)
    log_view(text, f"{name}.log", f"{scope}_{name}", live=live and status in ACTIVE, empty=empty)

    listing = st.expander("查看筛选结果明细", key=f"watch_table_{scope}", on_change="rerun")
    if listing.open:
        data = [_result_row(n, rows[n], job if tracked else None)
                for n in matches if not pinned or n != selected]
        if not data:
            listing.caption("当前筛选条件下暂无研报。")
            return
        listing.caption("可用因子 = 计算成功 + 复用。生成跳过不计入失败。「—」表示不适用、尚未结束或缺少记录。")
        listing.dataframe(
            data, hide_index=True, width="stretch", height="auto", placeholder="—",
            column_config={
                "研报": st.column_config.TextColumn(width=228),
                "最终状态": st.column_config.TextColumn(width=114),
                **{key: st.column_config.NumberColumn(width=56 if key == "复用" else 76,
                                                     alignment="center", format="%d", help=help_text)
                   for key, help_text in COUNT_HELP.items()},
            },
        )
