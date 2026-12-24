"""Agent Factor 因子研究平台。左侧选择研报因子挖掘或因子回测。

首次使用请先进入「研报因子挖掘 → 行情更新」。切换页面和选项不会启动任务。
不同时间戳可并行处理。在「研报因子挖掘 → 运行记录」统一查看进度、行情和逐篇研报日志。
"""

# Windows（PowerShell，项目自带 Python）
# Set-Location -LiteralPath (Join-Path ([Environment]::GetFolderPath('Desktop')) 'agent_factor copy')
# .\windows_runtime\python\python.exe -X utf8 -B -m streamlit run .\agent_factor_main.py --server.address 127.0.0.1 --server.port 8501
#
# macOS（终端，本机 aiagent_env 环境）
# cd "$HOME/Desktop/agent_factor copy"
# /opt/anaconda3/envs/aiagent_env/bin/python -B -m streamlit run agent_factor_main.py --server.address 127.0.0.1 --server.port 8501
#
# 项目移动或改名后，将第一行的目录换成实际项目根目录。已在根目录可直接运行第二行。
# 浏览器打开 http://127.0.0.1:8501 。后台任务进行时请保持服务运行，结束后用 Ctrl+C 停止。

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from initiate import task_manager as tasks
from initiate.resume_state import RESULT_SUFFIX
from market_data.market_panel import market_cutoff
from report_to_factor.factor_panel import render_factor
from backtest.factor_report import render_backtest

MODULES = ("研报因子挖掘", "因子回测")


def overview():
    folders = tasks.batches()
    values = sum(1 for _ in (folders[0] / "factor_data").rglob("*" + RESULT_SUFFIX)) if folders else 0
    experiments = tasks.RESULTS / "backtest_experiments"
    cards = [
        ("全局行情截止日", market_cutoff() or "待更新"),
        ("本地研报", f"{len(tasks.reports()):,} 篇"),
        ("最新批次因子值", f"{values:,} 个"),
        ("回测实验", f'{sum(1 for _ in experiments.glob("*/config.json")):,} 组'),
    ]
    st.html('<div class="af-overview">' + "".join(
        f"<div><span>{label}</span><strong>{value}</strong></div>" for label, value in cards
    ) + '</div>')


@st.fragment(run_every=5)
def _live_overview(active_ids):
    # 有任务结束时同步解除表单的占用提示，保留用户所在的模式和选择。
    if tuple(j["folder"] for j in tasks.running_jobs()) != active_ids:
        st.rerun()
    overview()


def main():
    st.set_page_config(page_title="Agent Factor · 因子研究平台", layout="wide")
    st.html("""
    <style>
    .block-container{padding-top:3.7rem;padding-bottom:2rem;max-width:1550px}
    [data-testid=stMetric]{border:1px solid #86a5a745;border-radius:12px;padding:12px 16px;background:#068a8309}
    [data-testid=stMetricValue]{font-weight:600;font-size:25px}
    [data-testid=stSidebar]{min-width:255px;max-width:300px}
    .af-brand{display:flex;align-items:center;gap:12px;font-size:21px;font-weight:700;margin-bottom:.4rem}
    .af-brand b{background:#116965;color:white;padding:8px 9px;border-radius:10px;font-size:17px}
    .af-brand small{display:block;font-weight:400;font-size:12px;letter-spacing:2px;opacity:.7}
    .af-overview{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid #79a5a54a;
        border-radius:12px;background:linear-gradient(115deg,#068a8311,transparent);padding:15px 0;row-gap:14px}
    .af-overview div{padding:0 1.4rem;border-left:1px solid #79a5a54a}
    .af-overview div:first-child{border-left:none}
    .af-overview span{opacity:.74;font-size:13px}
    .af-overview strong{display:block;font-size:21px;line-height:1.4;font-variant-numeric:tabular-nums}
    @media(max-width:760px){.af-overview{grid-template-columns:repeat(2,1fr)}
        .af-overview div{padding:0 12px}.af-overview strong{font-size:18px}}
    </style>
    """)
    # Streamlit 默认清理当前页面没渲染的控件。跨模块保留输入，操作按钮仍只响应点击。
    state = st.session_state
    retained = ("bt_", "factor_input_", "market_input_", "watch_filter_", "watch_report_")
    for key in list(state):
        if key.startswith(retained) or key in {"nav", "active_report", "watch_history"}:
            state[key] = state[key]
    if "incoming_batch" in state:
        state.module = "因子回测"
    elif state.get("module") == "行情更新":
        # 兼容合并前仍停留在旧行情页的浏览器会话。
        state.module = "研报因子挖掘"
        state.factor_input_mode = tasks.MODES["market"]
    elif state.get("module") not in MODULES:
        page = st.query_params.get("page")
        state.module = "因子回测" if page in {"batch", "detail", "compare"} else "研报因子挖掘"

    active = tasks.running_jobs()
    with st.sidebar:
        st.html('<div class="af-brand"><b>AF</b><div>Agent Factor<small>因子研究平台</small></div></div>')
        st.divider()
        module = st.radio("业务模块", MODULES, key="module", label_visibility="collapsed")
        st.divider()
        if active:
            st.caption(f"行情与因子任务运行中　{len(active)} 个")
            st.caption("在「研报因子挖掘 → 运行记录」查看进度和日志。")
    if active:
        _live_overview(tuple(job["folder"] for job in active))
    else:
        overview()
    if module == "研报因子挖掘":
        render_factor(active)
    else:
        render_backtest()


if __name__ == "__main__":
    main()
