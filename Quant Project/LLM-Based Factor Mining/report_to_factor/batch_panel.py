"""按实际因子值的覆盖日期选择需要更新的历史批次。"""
import streamlit as st

from initiate import task_manager as tasks
from report_to_factor.batch_status import inspect_batch

MARKERS = {"已更新": "🟢", "待更新": "🟡", "部分更新": "🟠", "运行中": "🔵", "排队中": "🔵"}


def _reset_table(selected=()):
    st.session_state.batch_selection = set(selected)
    st.session_state.batch_table_version = st.session_state.get("batch_table_version", 0) + 1


def _select_batches(rows, cutoff, queued):
    state = st.session_state
    available = {r.name for r in rows if r.eligible}
    # 编辑器回传的是行号。列表增删、批次转为运行中时按时间戳恢复选择，避免误选相邻批次。
    snapshot = tuple((r.name, r.eligible, r.status, r.current, r.factors, r.day, r.name in queued)
                     for r in rows)
    if state.get("batch_target") != cutoff:
        _reset_table()
        state.batch_target = cutoff
    if state.get("batch_snapshot") != snapshot:
        _reset_table(available.intersection(state.get("batch_selection", ())))
        state.batch_snapshot = snapshot

    a, b, c = st.columns([2, 1, 1], vertical_alignment="center")
    a.caption(f"共 {len(rows)} 个批次　·　{len(available)} 个可更新　·　已达标 {sum(r.status == '已更新' for r in rows)} 个")
    b.button("全选待更新批次", disabled=not available, width="stretch", on_click=_reset_table,
             args=(available,), help="包含仍有因子可重试的部分更新批次。已达标、运行中和缺少可用代码的批次会跳过。")
    c.button("取消全选", on_click=_reset_table, width="stretch")
    version = state.batch_table_version
    editor_key = f"batch_table_{version}"
    # 切换页面会清理旧控件。回来时用保留的批次名恢复手动勾选。
    if editor_key not in state:
        state.batch_seed = state.batch_selection & available
    data = []
    for row in rows:
        status = "排队中" if row.name in queued else row.status
        data.append({
            "选择": row.name in state.batch_seed, "批次时间戳": row.name,
            "研报数量": row.reports, "因子数量": row.factors, "因子值截止日": row.day or "—",
            "已达标 / 总数": f"{row.current} / {row.factors}" if cutoff else "—",
            "更新状态": f"{MARKERS.get(status, '')} {status}".strip(),
            "说明": ("等待同组前面的批次完成" if row.name in queued else
                   "请到「运行记录」查看进度" if row.status == "运行中" else row.detail),
        })
    edited = st.data_editor(
        data, hide_index=True, width="stretch", height=min(485, 40 + 36 * len(rows)),
        key=editor_key, disabled=[k for k in data[0] if k != "选择"],
        column_config={
            "选择": st.column_config.CheckboxColumn(width=60, pinned=True, help="勾选待更新或可重试的批次。"),
            "批次时间戳": st.column_config.TextColumn(width=205, pinned=True),
            "因子值截止日": st.column_config.TextColumn(
                width=120, help="每个因子取文件中最后一个交易日，再取其中最早的一天。缺失或损坏的文件不计入日期。"),
            "已达标 / 总数": st.column_config.TextColumn(
                width=115, help="实际覆盖到全局行情截止日的因子数 / 批次因子总数。缺少结果不会计入已达标。"),
            "更新状态": st.column_config.TextColumn(
                width=130, help="已更新表示全部达标。部分更新表示只有部分因子达标，或存在缺失、失败等情况，请查看说明。"),
            "说明": st.column_config.TextColumn(width="large"),
        },
    )
    checked = {item["批次时间戳"] for item in edited if item["选择"]}
    state.batch_selection = checked & available
    if checked - available:
        st.toast("只能选择待更新或仍可重试的批次，已移除不可更新的选择。")
        _reset_table(state.batch_selection)
        st.rerun()
    return [r.name for r in rows if r.name in state.batch_selection]


def render_batch_updates(cutoff, active):
    folders = tasks.batches()
    if not folders:
        st.info("暂无历史批次。请先在「新建批次」生成因子。")
        return
    busy = {job["batch"] for job in active if job.get("batch")}
    queued = {job["batch"] for job in active if job["progress"].get("stage") == "queued"}
    rows = [inspect_batch(folder, cutoff, busy=folder.name in busy) for folder in folders]
    st.subheader("批次更新")
    st.caption("勾选要更新的批次。每个批次只重算未达标的因子，已达标的直接复用。表格右上角可搜索时间戳。")
    selected = _select_batches(rows, cutoff, queued)
    if not cutoff:
        return
    if not any(row.eligible for row in rows):
        if all(row.status == "已更新" for row in rows):
            st.success("所有批次的因子值都已覆盖至全局行情截止日。")
        else:
            st.info("暂无可更新的批次。运行中的任务请到「运行记录」查看，缺少因子定义或代码的批次请检查续跑条件。")
        return
    a, b = st.columns([1, 2], vertical_alignment="bottom")
    key = "factor_input_recalc_calculation"
    st.session_state.setdefault(key, 10)
    count = a.number_input("每批计算并发数", 1, 10, key=key)
    b.caption(f"已选 {len(selected)} 个批次　·　目标交易日 {cutoff}。按时间戳从新到旧依次执行，进度和日志按批次保存。")
    st.caption("复用已保存的代码，不调用模型。成功后替换对应因子值，失败时保留原文件。")
    if notice := tasks.environment_notice():
        st.warning(notice)
    if st.button("更新选中批次", type="primary", width="stretch", disabled=not selected):
        try:
            jobs = tasks.start_recalculations(selected, calculation=count, cutoff=cutoff)
        except (OSError, ValueError, RuntimeError) as exc:
            st.error(str(exc))
            return
        _reset_table()
        if len(jobs) > 1:
            st.session_state.batch_notice = f"已提交 {len(jobs)} 个批次，将依次更新至 {cutoff}。可在下方切换批次查看日志。"
        return jobs[0]
