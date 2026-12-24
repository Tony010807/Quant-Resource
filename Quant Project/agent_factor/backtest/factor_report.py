"""由 agent_factor_main.py 加载的自定义回测和实验分析页面。"""

# 批量回测：选择“参数组合”或“自定义配置表”，核对预览并勾选后启动。各组串行执行。
# 运行期间请保持 Streamlit 进程开启。已完成实验独立保存，重新提交相同配置可复用成功记录。
# 自定义回测默认配置（新会话首次进入时）
# 同一会话切换页面会保留已选参数。点击“重新回测”才会提交，使用页面当前值。
# 因子批次     最新时间戳批次，因子选择留空时运行该批次全部 *_factor_values.parquet。
# 基准行情     优先使用沪深 300（csi300.parquet），缺失时选文件名排序后的首个可用基准。
# 回测区间     全部历史，不指定起止日期或快捷周期，不划分样本内外（Full）。
# 中性化       市值与行业联合中性化（--neutralize size_industry）。
# 调仓与分组   每 1 个交易日调仓，滚动 IC 持有期同为 1 日，分 5 组（--position-time 1 --groups 5）。
# 交易成本     单边滑点 0.20%，单边手续费 0.02%，合计 0.22%（--slippage 0.002 --commission 0.0002）。
# IC 分析      计算 Spearman RankIC，不额外计算 Pearson IC、IC 衰减及半衰期。
# 并行进程     --workers 10，实际进程数不超过本次因子文件数。
# 历史复用     自动复用参数、输入数据和回测代码签名匹配的成功实验，未匹配时重新计算。
# 实验输出     Final Result/backtest_experiments/<实验时间>/，配置和批次保存在 config.json，因子目录与汇总表同级，同名追加 _02 等编号。
# 行情准备     看板使用 Final Result/market_data/ 已有行情，提交回测时不会自动刷新。

import hashlib
import itertools
import math
from html import escape
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
import json
import re
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

from initiate.task_manager import BATCH_PATTERN, MARKET, RESULTS as BASE, batches, reserve_backtest
from market_data.market_panel import latest_trade_day
from report_to_factor.batch_status import result_day

PAGES = ["自定义回测", "因子总览", "单因子分析", "多因子对比", "实验对比", "回测诊断"]
PERIODS = {"Full": "全样本", "IS": "样本内", "OOS": "样本外"}


def load_rows(df, period):
    rows = df[df.状态 == "success"].copy()
    prefix = period + "_"
    if prefix + "多空年化" not in rows:
        return rows.iloc[:0]
    rows.columns = rows.columns.str.removeprefix(prefix)
    rows = rows.dropna(subset=["开始", "结束"]).copy()
    labels = rows["因子"].copy()
    repeated = labels.duplicated(False)
    labels = labels.where(~repeated, labels + " · " + rows.研报ID)
    seq = labels.groupby(labels).cumcount()
    rows["名称"] = labels.where(seq == 0, labels + " #" + (seq + 1).astype(str))
    return rows.set_index("名称").sort_values("多空年化", ascending=False)


def show(name):
    st.session_state.nav = "单因子分析"
    st.session_state.detail_target = name


def metrics(values):
    for col, (label, value) in zip(st.columns(len(values)), values):
        col.metric(label, value)


def table(rows):
    cols = [
        "多空年化",
        "夏普",
        "最大回撤",
        "RankIC",
        "日ICIR",
        "IC为正占比",
        "交易日数",
        "开始",
        "结束",
        "因子",
        "研报ID",
    ]
    fmt = {k: "{:.2%}" for k in ["多空年化", "最大回撤", "IC为正占比"]}
    fmt.update({"夏普": "{:.2f}", "RankIC": "{:.4f}", "日ICIR": "{:.3f}", "交易日数": "{:.0f}"})
    frame = rows.reindex(columns=cols)
    st.dataframe(frame.style.format(fmt, na_rep="—"), width="stretch")
    st.download_button("导出当前表格", frame.to_csv().encode("utf-8-sig"), "因子绩效.csv", "text/csv")


def chart(fig, h=320, key=None):
    fig.update_layout(
        height=h,
        margin=dict(t=10, b=10, r=18, l=5),
        legend_title_text="",
        legend=dict(orientation="h", y=-0.18),
    )
    fig.update_xaxes(gridcolor="#e2e9ed", zerolinecolor="#9aaeb7")
    fig.update_yaxes(gridcolor="#e2e9ed", zerolinecolor="#9aaeb7")
    st.plotly_chart(fig, key=key, width="stretch", config={"displayModeBar": False})


def overview(df, ok):
    metrics(
        [
            ("覆盖研报", df.研报ID.nunique()),
            ("回测因子", len(df)),
            ("成功", sum(df.状态 == "success")),
            ("跳过", sum(df.状态 == "skipped")),
            ("失败", sum(df.状态 == "failed")),
        ]
    )
    if ok.empty:
        st.info("当前区间没有可展示的绩效，请查看回测诊断。")
        return
    search, days = st.columns([3, 1])
    q = search.text_input("搜索因子或研报", placeholder="原始因子名或研报 ID").strip().lower()
    minimum = days.number_input("最少交易日", 0, value=0, step=20)
    labels = ok.因子 + " " + ok.研报ID
    ok = ok[labels.str.lower().str.contains(q, regex=False) & (ok.交易日数 >= minimum)]
    if ok.empty:
        st.info("没有符合条件的因子，请调整搜索条件。")
        return
    a, b = st.columns([1, 1.15])
    with a, st.container(border=True):
        k = st.selectbox(
            "按指标排序",
            ["RankIC", "多空年化", "日ICIR", "夏普", "最大回撤"],
            format_func=lambda key: "日均 RankIC" if key == "RankIC" else key,
        )
        d = ok.dropna(subset=[k]).sort_values(k, ascending=k == "最大回撤").iloc[::-1].reset_index()
        fig = px.bar(
            d,
            x=k,
            y="名称",
            orientation="h",
            hover_data=["交易日数", "因子"],
            labels={"RankIC": "日均 RankIC"},
        )
        fig.update_traces(marker_color=["#0a8983" if x >= 0 else "#cc745b" for x in d[k]])
        fig.update_yaxes(
            title=None,
            tickmode="array",
            tickvals=d.名称.tolist(),
            ticktext=[x if len(x) < 17 else x[:15] + "…" for x in d.名称],
        )
        fig.update_xaxes(title=None, tickformat=".0%" if k in ["多空年化", "最大回撤"] else ".3f")
        with st.container(height=390, border=False):
            chart(fig, max(365, len(d) * 26 + 45))
    with b, st.container(border=True):
        st.subheader("选股能力与多空收益")
        st.caption("每个点代表一个因子，点越大，回测天数越多。悬停查看详情。")
        fig = px.scatter(
            ok.reset_index(),
            x="RankIC",
            y="多空年化",
            hover_name="名称",
            size="交易日数",
            size_max=19,
            color_discrete_sequence=["#087f79"],
        )
        fig.update_yaxes(tickformat=".0%")
        chart(fig, 352)
    st.caption(f"当前显示 {len(ok)} 个因子。不同因子的回测区间可能不同。")
    left, right = st.columns([3, 1], vertical_alignment="bottom")
    n = left.selectbox("选择因子查看净值、IC 和研报逻辑", ok.index)
    right.button(
        "查看单因子分析 →",
        on_click=show,
        args=((ok.loc[n, "因子"], ok.loc[n, "研报ID"]),),
        type="primary",
        width="stretch",
    )
    table(ok)


def query_details(code_dir, factor):
    """读取批次中保存的字段清单与 SQL，不连接数据库。"""
    plan = factor.get("wind_query") or {}
    sql = plan.get("sql") or ""
    source = "factor.json"
    filename = factor.get("sql_file") or f"{factor['name']}.sql"
    path = code_dir / Path(filename.replace("\\", "/")).name
    if (
        path.suffix.lower() == ".sql"
        and path.is_file()
        and path.resolve().is_relative_to(code_dir.resolve())
    ):
        try:
            saved = path.read_text(encoding="utf-8-sig").strip()
        except (OSError, UnicodeError):
            saved = ""
        if saved:
            sql, source = saved, path.name
    return plan.get("mapping") or [], sql, source


def show_query(code_dir, factor):
    mapping, sql, source = query_details(code_dir, factor)
    with st.expander("取数代码（SQL）与来源字段"):
        if mapping:
            st.markdown("**Wind 来源表与字段**")
            for entry in mapping:
                table, fields = st.columns([1, 2])
                table.code(entry["table"], language=None, wrap_lines=True)
                date_col = entry.get("date_filter_column")
                if date_col:
                    table.caption(f"日期筛选字段　{date_col}")
                fields.text("、".join(entry["columns"]))
        if sql:
            st.markdown("**完整取数 SQL**")
            st.caption(f"来源　{source}。因子计算优先使用共享缓存，实际增量查询的日期范围可能不同。")
            st.code(sql, language="sql", wrap_lines=True)
        else:
            st.info("该因子没有保存取数 SQL。")


def research(batch, row):
    st.caption("研报 ID　" + row.研报ID)
    file = BASE / "factor_result" / batch / "factor_md" / row.研报ID / "factor.json"
    try:
        data = json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        st.info("该研报的提取记录暂不可用。")
        return
    f = next((x for x in data.get("factors", []) if x.get("name") == row.因子), None)
    if not f:
        st.info("没有找到与该因子同名的提取记录。")
        return
    st.subheader("投资逻辑")
    st.text(str(f.get("logic") or "未记录"))
    st.subheader("因子公式")
    st.code(str(f.get("formula") or "未记录"), language=None, wrap_lines=True)
    if f.get("evidence"):
        with st.expander("研报依据"):
            st.code(str(f["evidence"]), language=None, wrap_lines=True)
    show_query(BASE / "factor_result" / batch / "factor_code" / row.研报ID, f)
    if f.get("code"):
        with st.expander("计算代码"):
            st.code(str(f["code"]), language="python", wrap_lines=True)


PORTFOLIO = {
    "total_return": ("累计收益", ".2%"),
    "anl_return": ("年化收益", ".2%"),
    "anl_volatility": ("年化波动", ".2%"),
    "max_drawdown": ("最大回撤", ".2%"),
    "sharpe_ratio": ("夏普", ".2f"),
    "calmar_ratio": ("Calmar", ".3f"),
}

IC_STATS = {
    "ic_mean": ("均值", ".4f"),
    "ic_std": ("标准差", ".4f"),
    "icir": ("日 ICIR", ".3f"),
    "ic_positive_ratio": ("IC 为正占比", ".2%"),
    "ic_abs_gt_002": ("|IC| > 0.02 占比", ".2%"),
    "ic_days": ("IC 有效天数", ",.0f"),
    "ic_skewness": ("IC 偏度", ".4f"),
    "ic_kurtosis": ("IC 超额峰度", ".4f"),
    "autocorr_1d": ("1 日自相关", ".4f"),
    "autocorr_5d": ("5 日自相关", ".4f"),
    "autocorr_20d": ("20 日自相关", ".4f"),
    "ic_half_life": ("IC 半衰期（天）", ".0f"),
}


def metric_grid(items):
    """每行最多六项，空值不视为零。"""
    for i in range(0, len(items), 6):
        metrics(
            [
                (label, format(value, fmt) if pd.notna(value) else "—")
                for label, value, fmt in items[i : i + 6]
            ]
        )


def read_period(file, period):
    if not file.is_file():
        return pd.DataFrame()
    frame = pd.read_csv(file)
    return frame.loc[frame.period == period]


def detail_metrics(r, portfolio, ic):
    st.markdown("**多空组合**")
    labels = ["多空累计", "多空年化", "年化波动", "最大回撤", "夏普", "Calmar"]
    metric_grid([(label, r.get(label), fmt) for label, (_, fmt) in zip(labels, PORTFOLIO.values())])

    if not portfolio.empty:
        groups = portfolio.loc[portfolio.scope == "group"]
        if not groups.empty:
            st.markdown("**分组年化收益**")
            metric_grid([(row.group + " 年化", row.anl_return, ".2%") for row in groups.itertuples()])

    if ic.empty:
        st.markdown("**RankIC**")
        metric_grid(
            [
                (label, r.get(label), fmt)
                for label, fmt in [
                    ("RankIC", ".4f"),
                    ("原始RankIC", ".4f"),
                    ("日ICIR", ".3f"),
                    ("IC为正占比", ".2%"),
                    ("IC天数", ".0f"),
                ]
            ]
        )
        return

    values = ic.iloc[0]
    for method, title in [("spearman", "RankIC"), ("pearson", "Pearson IC")]:
        prefix = method + "_"
        if not any(key.startswith(prefix) for key in values.index):
            continue
        st.markdown(f"**{title} 统计与因子自相关**")
        items = []
        for suffix, (label, fmt) in IC_STATS.items():
            key = prefix + suffix
            if key in values:
                items.append((title if suffix == "ic_mean" else label, values[key], fmt))
        if method == "spearman" and "raw_rank_ic" in values:
            items.insert(6, ("原始 RankIC", values.raw_rank_ic, ".4f"))
        metric_grid(items)


def detail(root, r, period):
    # 批次从 Windows 复制过来时，原始绝对路径可能已经失效。
    folder = re.split(r"[/\\]", str(r.结果路径))[-1]
    path = root / folder if root.parent == EXPERIMENTS else root / r.研报ID / folder
    if not path.resolve().is_relative_to(root.resolve()):
        st.error("因子路径超出当前批次。")
        return
    st.caption(
        f"{r.因子}　 /　 {r.开始} 至 {r.结束}　 /　 {int(r.交易日数)} 个交易日　 /　 最后信号 {r.最后信号日}"
    )
    details = [f"持有期 {r.持有期交易日:g} 个交易日", f"方向 {r.方向:+g}", f"验证状态 {r.验证状态}"]
    if pd.notna(r.分界日期):
        details.append(f"分界日期 {r.分界日期}")
    if pd.notna(r.get("IC方向一致")):
        details.append(f"样本内外 IC 方向一致　{r['IC方向一致']}")
    st.caption("　 /　 ".join(details))
    portfolio = read_period(path / "metric_summary.csv", period)
    ic = read_period(path / "ic_summary.csv", period)
    detail_metrics(r, portfolio, ic)
    if period != "Full":
        st.caption("指标与表格按所选区间展示。下方图片保留回测框架导出的完整区间。")
    a, b, c = st.tabs(["分层净值与收益", "IC 分析", "研报逻辑与公式"])
    for tab, pic in [(a, "return_curve.png"), (b, "ic_analysis.png")]:
        with tab:
            if (path / pic).is_file():
                st.image(str(path / pic), width="stretch")
            else:
                st.info(f"缺少 {pic}")
    with a:
        if portfolio.empty:
            st.info("当前区间缺少分组绩效明细。")
        else:
            fields = {k: label for k, (label, _) in PORTFOLIO.items()}
            fmt = {label: "{:" + spec + "}" for label, spec in PORTFOLIO.values()}
            m = (
                portfolio.set_index("group")
                .reindex(columns=list(fields))
                .rename(columns=fields)
                .rename_axis("分组")
            )
            st.dataframe(m.style.format(fmt, na_rep="—"), width="stretch")
    with b:
        if ic.empty:
            st.info("当前区间缺少 IC 明细。")
        else:
            fields = {"raw_rank_ic": "原始 RankIC"}
            for method, title in [("spearman", "RankIC"), ("pearson", "Pearson IC")]:
                for suffix, (label, _) in IC_STATS.items():
                    key = method + "_" + suffix
                    if key in ic:
                        fields[key] = title + " " + label
            st.dataframe(
                ic.reindex(columns=list(fields)).rename(columns=fields), hide_index=True, width="stretch"
            )
    with c:
        research(result_batch(root), r)


def compare(ok):
    names = ok.index.tolist()
    picks = st.multiselect("选择对比因子", names, default=names[:3])
    if not picks:
        st.info("请选择因子。")
        return
    d = ok.loc[picks]
    if len(d[["开始", "结束"]].drop_duplicates()) > 1:
        st.caption("所选因子的回测区间不同。各组收益按各自有效区间计算。")
    col = sorted([k for k in d if re.fullmatch(r"G\d+年化", k)], key=lambda k: int(k[1:-2]))
    if col:
        s = d[col].reset_index().melt(id_vars="名称", var_name="分组", value_name="年化收益")
        st.subheader(f"{len(col)} 组年化收益")
        fig = px.bar(
            s,
            x="分组",
            y="年化收益",
            color="名称",
            barmode="group",
            color_discrete_sequence=["#087f79", "#547ab0", "#e59b50", "#995f90", "#76a969"]
            + px.colors.qualitative.Safe,
        )
        fig.update_yaxes(tickformat=".0%")
        chart(fig, 380)
    table(d)


def diagnostics(df, root):
    bad = df[df.状态 != "success"].copy()
    metrics(
        [
            ("成功", len(df) - len(bad)),
            ("跳过", sum(df.状态 == "skipped")),
            ("失败", sum(df.状态 == "failed")),
        ]
    )
    if bad.empty:
        st.success("本批次全部成功。")
    else:
        bad["类别"] = bad.原因.fillna("未记录原因").str.split("：", n=1).str[-1]
        counts = bad.类别.value_counts()
        cat = st.selectbox(
            "按原因筛选",
            ["全部"] + counts.index.tolist(),
            format_func=lambda x: x if x == "全部" else f"{x}（{counts[x]}）",
        )
        view = bad if cat == "全部" else bad[bad.类别 == cat]
        st.caption(f"共 {len(view)} 条记录")
        st.dataframe(view[["因子", "状态", "原因", "研报ID"]], hide_index=True, width="stretch")
    log = experiment_folder(root) / "backtest.log"
    if log.is_file() and st.checkbox("查看本次回测日志"):
        st.code(
            "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-300:]),
            language=None,
            wrap_lines=True,
        )


ENGINE = Path(__file__).resolve().parent
EXPERIMENTS = BASE / "backtest_experiments"
SUFFIX = "_factor_values.parquet"
MODES = {"size_industry": "市值＋行业", "size": "仅市值", "industry": "仅行业", "none": "不中性化"}
RANGES = {
    "all": "全部历史",
    "1w": "近 5 个交易日",
    "1m": "近 1 个月",
    "1q": "近 3 个月",
    "1y": "近 1 年",
    "custom": "自定义日期",
}


def read_config(folder):
    try:
        return json.loads((folder / "config.json").read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def result_root(folder, cfg):
    """新实验直接发布到实验目录，旧实验保留批次子目录。"""
    return folder if cfg.get("layout") == "flat" else folder / cfg["batch"]


def experiment_folder(root):
    return root if root.parent == EXPERIMENTS else root.parent


def result_batch(root):
    return read_config(root).get("batch", "") if root.parent == EXPERIMENTS else root.name


def signature(batch, files, params):
    """输入、行情或回测实现更新后，不再命中旧实验。"""
    sources = [
        *files,
        MARKET / "basic_data.parquet",
        MARKET / params["benchmark"],
        ENGINE / "factor_backtest.py",
        *sorted((ENGINE / "Modules").rglob("*.py")),
    ]
    stamps = []
    for path in sources:
        info = path.stat()
        stamps.append((str(path.relative_to(BASE.parent)), info.st_size, info.st_mtime_ns))
    payload = json.dumps([batch, params, stamps], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def execute_run(folder, source, selected, cfg):
    """后台线程仅启动现有 CLI 和写入独立实验目录，不调用 Streamlit API。"""
    result = result_root(folder, cfg)
    log = folder / "console.log"
    code = -1
    try:
        with tempfile.TemporaryDirectory(prefix="factor_run_") as tmp, log.open("wb") as out:
            input_dir = source
            if selected:
                input_dir = Path(tmp) / source.name
                for file in selected:
                    dest = input_dir / file.relative_to(source)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(file, dest)
            cmd = [
                sys.executable,
                "-X",
                "utf8",
                "-B",
                "-u",
                str(ENGINE / "factor_backtest.py"),
                "--factor-dir",
                str(input_dir),
                "--output-dir",
                str(folder),
                "--flat-output",
            ]
            for key, value in cfg["params"].items():
                flag = "--" + key
                if key == "benchmark":
                    value = MARKET / value
                if isinstance(value, bool):
                    if value:
                        cmd.append(flag)
                elif value is not None:
                    cmd.extend([flag, str(value)])
            env = dict(
                os.environ,
                OMP_NUM_THREADS="1",
                OPENBLAS_NUM_THREADS="1",
                MKL_NUM_THREADS="1",
                VECLIB_MAXIMUM_THREADS="1",
                PYTHONIOENCODING="utf-8",
            )
            code = subprocess.run(
                cmd, cwd=BASE.parent, stdout=out, stderr=subprocess.STDOUT, env=env
            ).returncode
    except Exception as exc:
        with log.open("a", encoding="utf-8") as out:
            print(str(exc), file=out)
    cfg["exit_code"] = code
    cfg["published"] = (result / "因子汇总.csv").is_file()
    temp = folder / "done.tmp"
    temp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(folder / "config.json")


def open_result(root, message, diagnostic=False):
    st.session_state.pending_result = (str(root), message, diagnostic)
    st.rerun()


@st.fragment(run_every=1)
def monitor(folder):
    active = active_single() == folder
    cfg = read_config(folder)
    log = folder / "console.log"
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    if "exit_code" in cfg:
        st.session_state.pop("running_folder", None)
        if cfg["published"]:
            open_result(
                result_root(folder, cfg),
                "回测完成" if cfg["exit_code"] == 0 else "部分因子失败或全部跳过，请查看诊断。",
                cfg["exit_code"] != 0,
            )
        st.session_state.run_error = text[-2200:] or "框架未生成可用结果。"
        st.rerun()
    if not active:
        st.session_state.pop("running_folder", None)
        st.session_state.run_error = text[-2200:] or "任务已结束，未能读取实验记录。"
        st.rerun()
    st.info("正在回测，完成后自动打开结果。")
    progress = re.findall(r"\[(\d+)/(\d+)\]", text)
    if progress:
        i, n = map(int, progress[-1])
        st.progress(i / n, text=f"已处理 {i} / {n} 个因子")
    st.code("\n".join(text.splitlines()[-10:]) or "正在准备输入文件…", language=None, wrap_lines=True)


def prepare_experiment(source, chosen, params, name, note):
    """单次和批量共用相同的命中规则与实验目录结构。"""
    key = signature(source.name, chosen, params)
    for file in sorted(EXPERIMENTS.glob("*/config.json"), reverse=True):
        old = read_config(file.parent)
        if old.get("batch") != source.name:
            continue
        root = result_root(file.parent, old)
        if (
            old.get("signature") == key
            and old.get("exit_code") == 0
            and (root / "因子汇总.csv").is_file()
        ):
            return file.parent, old, True
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for index in itertools.count(1):
        folder = EXPERIMENTS / (stamp if index == 1 else f"{stamp}_{index:02}")
        try:
            folder.mkdir(parents=True)
            break
        except FileExistsError:
            continue
    cfg = {
        "layout": "flat",
        "batch": source.name,
        "name": name,
        "note": note,
        "params": params,
        "files": [str(f.relative_to(source)) for f in chosen],
        "signature": key,
    }
    (folder / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return folder, cfg, False


@st.cache_resource
def batch_slot():
    """同一看板进程共享队列，切换页面或刷新浏览器不影响后台执行。"""
    return {"lock": threading.Lock(), "job": None, "single_folder": None, "single_thread": None}


def active_single():
    """刷新浏览器后，在同一个服务进程中恢复单次回测的监控。"""
    slot = batch_slot()
    with slot["lock"]:
        thread = slot["single_thread"]
        return slot["single_folder"] if thread and thread.is_alive() else None


def run_reserved(lease, target, *args):
    """计算结束后释放行情及批次占用，异常退出时也要释放。"""
    try:
        target(*args)
    finally:
        lease.close()


def batch_worker(job, source, chosen, plans):
    for i, (params, title, note) in enumerate(plans):
        task = job["tasks"][i]
        task["状态"] = "运行中"
        try:
            folder, cfg, reused = prepare_experiment(source, chosen, params, title, note)
            task["实验ID"] = folder.name
            if not reused:
                execute_run(folder, source, chosen, cfg)
            if cfg.get("published"):
                task["结果路径"] = str(result_root(folder, cfg))
            if cfg.get("exit_code") == 0 and cfg.get("published"):
                task["状态"] = "复用" if reused else "成功"
            else:
                log = folder / "console.log"
                lines = (
                    log.read_text(encoding="utf-8", errors="replace").splitlines()
                    if log.exists()
                    else []
                )
                task["说明"] = next(
                    (s for s in reversed(lines) if "批量回测完成" in s),
                    lines[-1] if lines else "未生成可用报告",
                )
                task["状态"] = "失败"
        except Exception as exc:
            task.update({"说明": str(exc), "状态": "失败"})


def start_batch(source, chosen, plans, lease):
    slot = batch_slot()
    with slot["lock"]:
        previous = slot["job"]
        if previous and previous["thread"].is_alive():
            raise OSError("已有批量回测正在运行。")
        tasks = [
            {
                "序号": i,
                "状态": "等待",
                "配置": experiment_names(p)[0],
                "滑点": f"{p['slippage']:.4%}",
                "手续费": f"{p['commission']:.4%}",
                "实验ID": "",
                "说明": "",
            }
            for i, (p, _, _) in enumerate(plans, 1)
        ]
        job = {"tasks": tasks, "batch": source.name, "count": len(chosen)}
        thread = threading.Thread(
            target=run_reserved, args=(lease, batch_worker, job, source, chosen, plans), daemon=True
        )
        job["thread"] = thread
        thread.start()
        slot["job"] = job


def compare_queue(paths):
    st.session_state.queue_compare = paths
    st.session_state.nav = "实验对比"


def batch_status(job):
    tasks = [row.copy() for row in job["tasks"]]
    counts = {
        state: sum(row["状态"] == state for row in tasks) for state in ("成功", "复用", "失败", "等待")
    }
    done = sum(counts[k] for k in ("成功", "复用", "失败"))
    st.progress(
        done / len(tasks),
        text=f"批量回测　{done} / {len(tasks)} 组已完成　·　每组 {job['count']} 个因子",
    )
    metrics(list(counts.items()))
    current = next((t for t in tasks if t["状态"] == "运行中"), None)
    if current:
        st.caption(
            f"正在执行第 {current['序号']} 组　·　{current['配置']}　·　请保持 Streamlit 服务运行。"
        )
        if current["实验ID"]:
            log = EXPERIMENTS / current["实验ID"] / "console.log"
            if log.exists():
                progress = re.findall(
                    r"\[(\d+)/(\d+)\]", log.read_text(encoding="utf-8", errors="replace")
                )
                if progress:
                    i, n = map(int, progress[-1])
                    st.progress(i / n, text=f"本组因子进度 {i} / {n}")
    frame = pd.DataFrame(tasks).drop(columns="结果路径", errors="ignore")
    st.dataframe(frame, hide_index=True, width="stretch")
    if done == len(tasks):
        paths = [row["结果路径"] for row in tasks if row.get("结果路径")]
        a, b = st.columns(2)
        a.button(
            "对比本批实验",
            on_click=compare_queue,
            args=(paths,),
            disabled=len(paths) < 2,
            width="stretch",
        )
        b.download_button(
            "下载批量执行清单",
            frame.to_csv(index=False).encode("utf-8-sig"),
            "BatchResults.csv",
            "text/csv",
            width="stretch",
        )


@st.fragment(run_every=1)
def monitor_batch():
    job = batch_slot()["job"]
    if not job or not job["thread"].is_alive():
        st.rerun()
    batch_status(job)


BATCH_COLUMNS = ["调仓天数", "分组数", "中性化", "滑点（%）", "手续费（%）"]


def batch_plans(common):
    method = st.radio("配置方式", ["参数组合", "自定义配置表"], horizontal=True, key="bt_batch_method")
    columns = BATCH_COLUMNS
    if method == "参数组合":
        st.caption("每项可输入一个或多个值，用中英文逗号、空格或分号分隔。滑点和手续费按百分数填写，0.2 表示 0.2%。")
        a, b, c = st.columns(3)

        def numbers(col, index):
            hint = {3: "0.2", 4: "0.02"}.get(index, "输入一个或多个数值")
            text = col.text_input(columns[index], key=f"bt_values_{index}", placeholder=hint)
            values = [v for v in re.split(r"[,，;；、\s]+", text.strip()) if v]
            if index in (3, 4):
                values = [v.removesuffix("%").removesuffix("％") for v in values]
            return list(dict.fromkeys(values))

        holds = numbers(a, 0)
        groups = numbers(b, 1)
        modes = c.multiselect("中性化", list(MODES.values()), key="bt_batch_modes", placeholder="选择一种或多种")
        slips = numbers(a, 3)
        fees = numbers(b, 4)
        axes = [holds, groups, modes, slips, fees]
        count = math.prod(map(len, axes))
        if not count:
            st.info("请填写调仓天数、分组数、滑点和手续费，并选择中性化方式。")
            return []
        if count > 10000:
            st.warning("单次预览超过 10,000 组，请拆成几批以免浏览器卡顿。")
            return []
        raw = itertools.product(*axes)
    else:
        st.caption("每行一组配置。双击单元格修改，使用表格底部的加号增加行。滑点和手续费按百分数填写。")
        initial = pd.DataFrame(
            {k: pd.Series(dtype=t) for k, t in zip(columns, ("int64", "int64", "str", "float64", "float64"))}
        )
        initial = st.session_state.get("manual_seed", initial)
        custom = st.data_editor(
            initial,
            hide_index=True,
            num_rows="dynamic",
            width="stretch",
            key="batch_manual",
            column_config={
                columns[0]: st.column_config.NumberColumn(min_value=1, step=1, required=True),
                columns[1]: st.column_config.NumberColumn(min_value=2, step=1, required=True),
                columns[2]: st.column_config.SelectboxColumn(
                    options=list(MODES.values()), required=True
                ),
                **{
                    k: st.column_config.NumberColumn(
                        min_value=0.0, step=0.0001, format="%.4f", required=True
                    )
                    for k in columns[3:]
                },
            },
        )
        st.session_state.manual_latest = custom.copy()
        raw = custom.itertuples(index=False, name=None)
    reverse = {label: mode for mode, label in MODES.items()}
    current = {}
    for i, (days, groups, mode, slip, fee) in enumerate(raw, 1):
        try:
            days, groups, slip, fee = map(float, (days, groups, slip, fee))
            if not (
                days.is_integer()
                and days >= 1
                and groups.is_integer()
                and groups >= 2
                and 0 <= slip
                and 0 <= fee
                and slip + fee < 100
                and mode in reverse
            ):
                raise ValueError
        except (ValueError, TypeError):
            st.error(
                f"第 {i} 组配置无效。调仓天数和分组数须为正整数，至少 2 组，费用非负且合计低于 100%。"
            )
            return []
        pair = (int(days), int(groups), reverse[mode], round(slip / 100, 10), round(fee / 100, 10))
        current[pair] = None

    state = st.session_state
    saved = state.get("batch_saved_pairs", [])
    pairs = list(dict.fromkeys([*saved, *current]))
    if not pairs:
        st.info("请添加至少一组配置。")
        return []
    fields = ("position-time", "groups", "neutralize", "slippage", "commission")
    plans = [{**common, **dict(zip(fields, pair))} for pair in pairs]
    # 表格变化时按参数组合恢复勾选，避免按行号错配。编辑期间保持初始表格稳定。
    fingerprint = hashlib.sha256(repr((pairs, common, saved)).encode()).hexdigest()[:16]
    unchecked = state.setdefault("batch_unchecked", set())
    labels = state.setdefault("batch_pair_labels", {})
    editor_key = "batch_preview_" + fingerprint
    if state.get("batch_preview_id") != fingerprint or editor_key not in state:
        state.batch_preview_labels = labels.copy()
        state.batch_preview_id = fingerprint
        state.batch_preview_checks = [pair not in unchecked for pair in pairs]
    saved_set = set(saved)
    st.markdown(f"**运行预览 · {len(plans)} 组不同配置**")
    st.caption("双击实验名称或备注可逐组填写，保留组合时一起保留。名称留空时按参数自动命名。复用历史结果时保留原记录。")
    preview = pd.DataFrame(
        [
            {
                "运行": checked,
                "实验名称": state.batch_preview_labels.get(pair, ("", ""))[0],
                "备注": state.batch_preview_labels.get(pair, ("", ""))[1],
                "来源": "已保留" if pair in saved_set else "当前输入",
                "调仓天数": p["position-time"],
                "分组数": p["groups"],
                "中性化": MODES[p["neutralize"]],
                "滑点（%）": p["slippage"] * 100,
                "手续费（%）": p["commission"] * 100,
                "完整实验名称": experiment_names(p)[1],
            }
            for p, pair, checked in zip(plans, pairs, state.batch_preview_checks)
        ]
    )
    selection = st.data_editor(
        preview,
        hide_index=True,
        width="stretch",
        disabled=list(preview.columns[3:]),
        key=editor_key,
        column_config={
            "运行": st.column_config.CheckboxColumn(pinned=True),
            "实验名称": st.column_config.TextColumn(width=190, max_chars=100),
            "备注": st.column_config.TextColumn(width=220),
            "完整实验名称": st.column_config.TextColumn(width=540),
        },
    )
    selected = []
    for pair, checked, name, note in zip(pairs, selection["运行"], selection["实验名称"], selection["备注"]):
        labels[pair] = ("" if pd.isna(name) else name.strip(), "" if pd.isna(note) else note.strip())
        if checked:
            unchecked.discard(pair)
            selected.append(pair)
        else:
            unchecked.add(pair)
    st.caption(f"已保留 {len(saved)} 组。改参数前先保留勾选的组合，再继续添加。所有组合共用上方因子、日期和基准等设置。")
    left, right = st.columns(2)
    if left.button("保留已勾选组合", disabled=not any(p not in saved_set for p in selected), width="stretch"):
        state.batch_saved_pairs = list(dict.fromkeys([*saved, *selected]))
        st.rerun()
    if right.button("清空保留列表", disabled=not saved, width="stretch"):
        state.batch_saved_pairs = []
        st.rerun()
    return [(p, *labels[pair]) for p, pair in zip(plans, pairs) if pair not in unchecked]


def run_panel():
    st.title("自定义回测")
    st.caption("修改参数不会触发回测。结果保存在 Final Result/backtest_experiments，原批次保持不变。")
    running = st.session_state.get("running_folder") or active_single()
    if running:
        st.session_state.running_folder = str(running)
        monitor(Path(running))
        return
    job = batch_slot()["job"]
    if job and job["thread"].is_alive():
        monitor_batch()
        return
    if job:
        with st.expander("最近一次批量回测 · " + job["batch"], expanded=True):
            batch_status(job)
    batch_mode = (
        st.radio("回测模式", ["单次回测", "批量回测"], horizontal=True, key="bt_mode_select")
        == "批量回测"
    )
    if "run_error" in st.session_state:
        st.error("本次回测未生成报告，请检查参数和数据。")
        st.code(st.session_state.pop("run_error"), language=None, wrap_lines=True)
    sources = batches()
    if not sources:
        st.warning("未找到框架支持的时间戳批次。")
        return
    with st.container(border=True):
        st.subheader("因子与行情")
        a, b = st.columns([2, 1])
        source = a.selectbox("因子批次", sources, format_func=lambda p: p.name, key="bt_source")
        basic = MARKET / "basic_data.parquet"
        if not basic.is_file():
            st.warning("缺少个股基础行情文件 basic_data.parquet，请前往「研报因子挖掘 → 行情更新」。")
            return
        benchmarks = sorted(p.name for p in MARKET.glob("*.parquet") if p.is_file() and p != basic)
        if not benchmarks:
            st.warning("缺少基准行情文件，请前往「研报因子挖掘 → 行情更新」。")
            return
        benchmark = b.selectbox(
            "基准行情",
            benchmarks,
            key="bt_benchmark",
            index=benchmarks.index("csi300.parquet") if "csi300.parquet" in benchmarks else 0,
        )
        stock_day, index_day = latest_trade_day(basic), latest_trade_day(MARKET / benchmark)
        files = sorted(p for p in source.rglob("*" + SUFFIX) if p.is_file())
        if not files:
            st.warning("该批次没有因子值文件。")
            return
        labels = {p: f"{p.name.removesuffix(SUFFIX)} · {p.parent.parent.name}" for p in files}
        selected = st.multiselect(
            "回测因子（留空运行全部）",
            files,
            format_func=labels.get,
            key="bt_inputs_" + source.name,
        )
        days = [result_day(path) for path in selected or files]
        cutoff = min(days)
        st.caption(
            f"个股最新交易日　{stock_day or '未知'}　·　基准最新交易日　{index_day or '未知'}"
            f"　·　所选因子共同截止日　{cutoff or '未知'}"
        )
        if not cutoff:
            st.warning("部分因子值文件为空或不可读，请检查批次结果。")
        elif len({stock_day, index_day, *days}) > 1:
            st.warning("行情或所选因子的实际截止日不一致。可到「更新已有因子值」补算落后项，或自定义回测截止日期。")
        a, b = st.columns(2)
        span = a.selectbox("回测范围", list(RANGES), format_func=RANGES.get, key="bt_span")
        split_enabled = b.checkbox("划分样本内外（IS / OOS）", key="bt_split_enabled")
        start = end = split = None
        if span == "custom":
            start = a.date_input("开始日期", value=None, min_value="1990-01-01", key="bt_start")
            end = a.date_input("截止日期", value=None, min_value="1990-01-01", key="bt_end")
        if split_enabled:
            split = b.date_input(
                "样本外起始日（含）", value=None, min_value="1990-01-01", key="bt_split"
            )
        st.caption("快捷区间截至行情末日。若因子或中性化数据提前截止，近期可能没有可用信号。")
    with st.container(border=True):
        st.subheader("各组共用设置" if batch_mode else "组合与交易成本")
        a, b, c = st.columns(3)
        for field, default in {"hold": 1, "groups": 5, "slip": 0.2, "fee": 0.02, "workers": 10}.items():
            st.session_state.setdefault("bt_" + field, default)
        if not batch_mode:
            mode = a.selectbox("中性化方式", list(MODES), format_func=MODES.get, key="bt_mode")
            hold = b.number_input("调仓间隔与 IC 持有期（交易日）", 1, key="bt_hold")
            groups = c.number_input("分组数量", 2, key="bt_groups")
            slip = a.number_input("单边滑点（%）", 0.0, 100.0, step=0.01, format="%.4f", key="bt_slip")
            fee = b.number_input("单边手续费（%）", 0.0, 100.0, step=0.01, format="%.4f", key="bt_fee")
        workers = c.number_input(
            "并行进程数",
            1,
            key="bt_workers",
            help="框架默认 10，每个进程各读一份行情。内存有限时建议调小。",
        )
        pearson = a.checkbox("额外计算 Pearson IC", key="bt_pearson")
        half = b.checkbox("计算 IC 衰减和半衰期", key="bt_half")
    params = {
        "benchmark": benchmark,
        "workers": workers,
        "pearson": pearson,
        "half-life": half,
        "duration": span if span not in ("all", "custom") else None,
        "start-date": str(start) if start else None,
        "end-date": str(end) if end else None,
        "split-date": str(split) if split else None,
    }
    if batch_mode:
        with st.container(border=True):
            st.subheader("批量实验配置")
            plans = batch_plans(params)
        st.caption(
            f"已勾选 {len(plans)} 组 × {len(selected) or len(files)} 个因子。各组依次执行，复用已有结果，单组失败后继续。"
        )
    else:
        params.update(
            {
                "neutralize": mode,
                "position-time": hold,
                "groups": groups,
                "slippage": round(slip / 100, 10),
                "commission": round(fee / 100, 10),
            }
        )
        st.caption(
            f"本次选择 {len(selected) or len(files)} 个因子　·　{MODES[mode]}　·　每 {hold} 个交易日调仓　·　单边总成本 {fee+slip:.4f}%"
        )
        with st.container(border=True):
            st.subheader("实验名称与备注")
            custom = st.text_input(
                "实验名称（可选）",
                placeholder="例如 Low Turnover · Industry Neutral",
                key="bt_name",
                max_chars=100,
            ).strip()
            note = st.text_area(
                "实验备注（可选）", placeholder="记录本次验证的假设或参数变化", key="bt_note", height=80
            ).strip()
            st.caption("自动生成的英文名称 · 自定义名称优先显示，参数明细始终保留")
            st.code(experiment_names(params)[1], language=None, wrap_lines=True)
            st.caption("名称和备注仅随新实验保存。复用历史结果时保留原记录。")
    if not st.button(
        "开始批量回测" if batch_mode else "重新回测",
        type="primary",
        width="stretch",
        disabled=batch_mode and not plans,
    ):
        return
    if span == "custom" and not (start or end):
        st.error("请至少填写一个起止日期。")
        return
    if (
        start
        and end
        and start > end
        or split_enabled
        and (not split or start and split <= start or end and split > end)
    ):
        st.error("请检查日期顺序，样本外起始日须晚于开始日期且不晚于截止日期。")
        return
    if not batch_mode and slip + fee >= 100:
        st.error("滑点与手续费之和须小于 100%。")
        return
    chosen = sorted(selected or files)
    lease = None
    try:
        lease = reserve_backtest(source.name)
        if batch_mode:
            if "manual_latest" in st.session_state:
                st.session_state.manual_seed = st.session_state.manual_latest
            start_batch(source, chosen, plans, lease)
            lease = None
            st.rerun()
        folder, cfg, reused = prepare_experiment(source, chosen, params, custom, note)
        if reused:
            open_result(result_root(folder, cfg), "已复用相同数据与参数的历史结果")
        slot = batch_slot()
        thread = threading.Thread(
            target=run_reserved, args=(lease, execute_run, folder, source, selected, cfg), daemon=True
        )
        with slot["lock"]:
            thread.start()
            lease = None
            slot["single_folder"] = folder
            slot["single_thread"] = thread
        st.session_state.running_folder = str(folder)
        st.rerun()
    except (OSError, RuntimeError) as exc:
        st.error(f"无法准备回测：{exc}")
    finally:
        if lease is not None:
            lease.close()


NEUTRAL_NAMES = {
    "size_industry": "Size+Industry",
    "industry": "Industry",
    "size": "Size",
    "none": "NoNeutralization",
}


def experiment_names(params):
    """文件夹仍用时间戳，界面名称直接从参数生成，兼容已有实验。"""
    mode = NEUTRAL_NAMES.get(params.get("neutralize"), "Unknown")
    short = f"{params['position-time']}D · {params['groups']}G · {mode}"
    split = params.get("split-date")
    sample = f"IS-OOS_{split}" if split else "FullSample"
    span = params.get("duration") or "AllHistory"
    if params.get("start-date") or params.get("end-date"):
        span = f"{params.get('start-date') or 'Start'}_to_{params.get('end-date') or 'End'}"
    fields = [
        f"Rebalance_{params['position-time']}D",
        f"{params['groups']}Groups",
        mode,
        Path(params.get("benchmark") or "Unknown").stem.upper(),
        span,
        sample,
    ]
    for key, label in [("slippage", "Slippage"), ("commission", "Commission")]:
        if params.get(key) is not None:
            fields.append(f"{label}_{params[key]*10000:g}bps")
    fields.extend(
        [
            "RankIC+Pearson" if params.get("pearson") else "RankIC",
            "HalfLifeOn" if params.get("half-life") else "HalfLifeOff",
        ]
    )
    return short, "__".join(fields)


def experiment_info(path, cfg):
    p = cfg["params"]
    short, full = experiment_names(p)
    custom = cfg.get("name", "").strip()
    stamp = experiment_folder(path).name
    try:
        when = datetime.strptime(stamp[:15], "%Y%m%d-%H%M%S").strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        when = stamp
    return {
        "实验名称": custom or short,
        "运行时间": when,
        "调仓天数": p["position-time"],
        "分组数": p["groups"],
        "中性化": NEUTRAL_NAMES.get(p.get("neutralize"), "Unknown"),
        "样本划分": "IS/OOS" if p.get("split-date") else "Full",
        "分界日": p.get("split-date") or "—",
        "基准": Path(p.get("benchmark") or "Unknown").stem.upper(),
        "单边滑点": f"{p['slippage']:.4%}",
        "单边手续费": f"{p['commission']:.4%}",
        "回测范围": p.get("duration")
        or (
            f"{p.get('start-date') or 'Start'} to {p.get('end-date') or 'End'}"
            if p.get("start-date") or p.get("end-date")
            else "AllHistory"
        ),
        "Pearson IC": "On" if p.get("pearson") else "Off",
        "IC 半衰期": "On" if p.get("half-life") else "Off",
        "运行日期": when[:10],
        "备注": cfg.get("note", ""),
        "完整名称": full,
        "因子数量": len(cfg["files"]),
        "实验ID": stamp,
    }


def experiment_list(paths, scope, *, by_factor=False, pinned=None, show_filters=True):
    """先根据参数过滤，再从每组中保留最新成功版本。"""
    configs = {p: read_config(experiment_folder(Path(p))) for p in paths}
    rows = {p: experiment_info(Path(p), cfg) for p, cfg in configs.items()}
    # 简称相同时只补充有差异的参数，方便在选择前辨认。
    similar = {}
    for path, row in rows.items():
        similar.setdefault(row["实验名称"], []).append(path)
    for paths_in_group in similar.values():
        if len(paths_in_group) < 2:
            continue
        for field, prefix in [
            ("调仓天数", "D="),
            ("分组数", "G="),
            ("中性化", ""),
            ("分界日", "Split="),
            ("回测范围", ""),
            ("基准", ""),
            ("单边滑点", "Slip="),
            ("单边手续费", "Fee="),
            ("Pearson IC", "Pearson="),
            ("IC 半衰期", "HalfLife="),
        ]:
            if len({rows[p][field] for p in paths_in_group}) > 1:
                for p in paths_in_group:
                    rows[p]["实验名称"] += f" · {prefix}{rows[p][field]}"
    visible = list(paths)
    if show_filters:
        with st.expander("筛选实验"):
            query = (
                st.text_input(
                    "搜索名称、备注或参数",
                    key=scope + "_search",
                    placeholder="例如 Industry、20bps、2024-01-01",
                )
                .casefold()
                .strip()
            )
            if query:
                visible = [
                    p for p in visible if query in " ".join(map(str, rows[p].values())).casefold()
                ]
            cols = st.columns(3 if by_factor else 1)
            for i, k in enumerate(
                [
                    "调仓天数",
                    "分组数",
                    "中性化",
                    "样本划分",
                    "分界日",
                    "基准",
                    "单边滑点",
                    "单边手续费",
                    "回测范围",
                    "Pearson IC",
                    "IC 半衰期",
                    "运行日期",
                ]
            ):
                values = sorted({r[k] for r in rows.values()}, reverse=k == "运行日期")
                if len(values) < 2:
                    continue
                chosen = cols[i % len(cols)].multiselect(
                    k, values, key=scope + "_" + k, placeholder="全部"
                )
                if chosen:
                    visible = [p for p in visible if rows[p][k] in chosen]
    versions = {}
    for p in visible:
        cfg = configs[p]
        # 进程数不影响回测定义。总览还要区分批次及选取的因子集合。
        params = {k: v for k, v in cfg["params"].items() if k != "workers"}
        inputs = () if by_factor else tuple(sorted(f.replace("\\", "/") for f in cfg["files"]))
        group = (cfg["batch"], inputs, json.dumps(params, sort_keys=True))
        if not by_factor and cfg.get("exit_code") != 0:
            group = (group, p)
        versions.setdefault(group, []).append(p)
    latest = {items[0] for items in versions.values()}
    if len(visible) > len(latest):
        history = st.checkbox(
            "显示历史版本",
            key=scope + "_history",
            help="默认每种参数组合只显示最近一次成功记录。展开后可对比相同参数在不同日期的表现。",
        )
        if not history:
            visible = [p for p in visible if p in latest or p == pinned]
    if not visible:
        st.info("没有符合条件的实验，请调整筛选条件。")
    return {p: rows[p] for p in visible}


def show_experiment(info):
    st.caption("完整实验名称")
    st.code(info["完整名称"], language=None, wrap_lines=True)
    if info["备注"]:
        st.text(info["备注"])


def comparison_picker(runs, batch, factor):
    st.markdown("**选择历史回测**")
    scope = "compare_" + hashlib.sha256(repr((batch, factor)).encode()).hexdigest()[:16]
    rows = experiment_list(runs, scope, by_factor=True, show_filters=False)
    if not rows:
        return [], {}
    if len(rows) < 2:
        st.info("当前只有一条记录。请勾选“显示历史版本”以选择更多记录。")
        return [], {}
    paths = list(rows)
    grid = pd.DataFrame(list(rows.values())).drop(columns=["运行日期"])
    ids = [f"E{i+1:02}" for i in range(len(paths))]
    grid.insert(0, "编号", ids)
    grid.insert(0, "对比", [i < 3 for i in range(len(paths))])
    fingerprint = hashlib.sha256(json.dumps(paths).encode()).hexdigest()[:16]
    st.caption("勾选两次或更多回测。点击列名排序，向右滚动查看成本、备注和完整英文名称。")
    edited = st.data_editor(
        grid,
        hide_index=True,
        width="stretch",
        height=min(390, 40 + 35 * len(grid)),
        disabled=list(grid.columns[1:]),
        key=scope + "_" + fingerprint,
        column_config={
            "对比": st.column_config.CheckboxColumn(width=54, pinned=True),
            "编号": st.column_config.TextColumn(width=60, pinned=True),
            "实验名称": st.column_config.TextColumn(width=225),
            "完整名称": st.column_config.TextColumn(width=650),
        },
    )
    selected = [p for p, checked in zip(paths, edited["对比"]) if checked]
    labels = {p: f"{ids[i]} · {rows[p]['调仓天数']}D" for i, p in enumerate(paths)}
    if selected:
        with st.expander(f"查看已选实验的完整名称与备注（{len(selected)}）"):
            for p in selected:
                st.text(f"{labels[p]}  |  {rows[p]['实验名称']}  |  {rows[p]['运行时间']}")
                show_experiment(rows[p])
    return selected, labels


def report_choices():
    choices = {}
    for file in sorted(EXPERIMENTS.glob("*/config.json"), reverse=True):
        cfg = read_config(file.parent)
        if cfg.get("published"):
            path = result_root(file.parent, cfg)
            if (path / "因子汇总.csv").is_file():
                info = experiment_info(path, cfg)
                choices[str(path)] = f"{info['实验名称']} · {info['运行时间']}"
    return choices


def run_parameters(root, row, period):
    params = read_config(experiment_folder(root)).get("params", {})
    groups = sum(bool(re.fullmatch(period + r"_G\d+年化", k)) and pd.notna(v) for k, v in row.items())
    info = {
        "调仓与持有期": f"{row.持有期交易日:g} 日",
        "分组数量": str(groups) if groups else "未记录",
        "因子方向": f"{row.方向:+g}",
        "样本外起始日": str(row.分界日期) if pd.notna(row.分界日期) else "未切分",
        "中性化": MODES.get(params.get("neutralize"), "未记录"),
        "基准": params.get("benchmark", "未记录"),
    }
    for key, label in [("slippage", "单边滑点"), ("commission", "单边手续费")]:
        info[label] = f"{params[key]:.4%}" if key in params else "未记录"
    for key, label in [("pearson", "Pearson IC"), ("half-life", "IC 半衰期")]:
        info[label] = ("开启" if params[key] else "关闭") if key in params else "未记录"
    info["回测范围"] = RANGES.get(params.get("duration"), "全部历史") if params else "未记录"
    if params.get("start-date") or params.get("end-date"):
        info["回测范围"] = f"{params.get('start-date') or '不限'} 至 {params.get('end-date') or '不限'}"
    info["并行进程数"] = str(params.get("workers", "未记录"))
    return info


@st.cache_data(show_spinner=False, max_entries=256)
def load_history_csv(path, modified_ns, size):
    """按文件时间和大小缓存汇总，避免每次勾选都重读全部历史。"""
    return pd.read_csv(path, dtype={"研报ID": str, "因子": str})


def successful_runs(choices, batch):
    records = {}
    for path in choices:
        root = Path(path)
        if result_batch(root) != batch:
            continue
        try:
            file = root / "因子汇总.csv"
            info = file.stat()
            frame = load_history_csv(file, info.st_mtime_ns, info.st_size)
        except (ValueError, OSError):
            st.warning(f"无法读取 {choices[path]}，已跳过。")
            continue
        for _, row in frame[frame.状态 == "success"].iterrows():
            records.setdefault((row.因子, row.研报ID), {})[path] = row
    return records


def single_history(choices):
    st.title("单因子分析")
    if not choices:
        st.info("暂无可用的回测结果。")
        return
    batches = sorted({result_batch(Path(p)) for p in choices}, reverse=True)
    active = result_batch(Path(st.session_state.get("active_report", "")))
    left, right = st.columns([1, 2])
    batch = left.selectbox("因子批次", batches, index=batches.index(active) if active in batches else 0)
    records = successful_runs(choices, batch)
    if not records:
        st.info("该批次暂无成功回测的因子。")
        return
    keys = sorted(records, key=lambda key: (-len(records[key]), key))
    labels = {}
    seen = {}
    for key in keys:
        name = key[0]
        seen[name] = seen.get(name, 0) + 1
        suffix = f"（同名 {seen[name]}）" if seen[name] > 1 else ""
        labels[key] = f"{name}{suffix}"
    target = st.session_state.pop("detail_target", None)
    factor = right.selectbox(
        "选择因子",
        keys,
        format_func=labels.get,
        index=keys.index(target) if target in keys else 0,
        key="single_factor_" + batch,
    )
    runs = records[factor]
    # 使用结果文件的写入时间，保留迁移前的回测完成顺序。
    stamps = {p: (Path(p) / "因子汇总.csv").stat().st_mtime_ns for p in runs}
    ordered = sorted(runs, key=lambda p: (stamps[p], p), reverse=True)
    visible = experiment_list(ordered, "detail_" + str(factor), by_factor=True, show_filters=False)
    if not visible:
        return
    options = {
        p: f"{info['实验名称']} ｜ {info['样本划分']} ｜ {info['运行时间']}"
        for p, info in visible.items()
    }
    if ordered[0] in options:
        options[ordered[0]] = "最近成功 · " + options[ordered[0]]
    left, right = st.columns([3, 1])
    selected = left.selectbox(
        "历史回测记录",
        list(visible),
        format_func=options.get,
        key=f"history_{batch}_{factor}_{stamps[ordered[0]]}",
    )
    root = Path(selected)
    row = runs[selected]
    periods = [k for k in PERIODS if pd.notna(row.get(k + "_开始")) and pd.notna(row.get(k + "_结束"))]
    if not periods:
        st.info("该记录缺少有效回测区间。")
        return
    period = right.selectbox("样本区间", periods, format_func=PERIODS.get)
    params = run_parameters(root, row, period)
    with st.container(border=True):
        st.markdown("**当前回测参数**")
        show_experiment(visible[selected])
        cols = st.columns(4)
        for i, key in enumerate(
            [
                "调仓与持有期",
                "分组数量",
                "中性化",
                "基准",
                "单边滑点",
                "单边手续费",
                "样本外起始日",
                "回测范围",
            ]
        ):
            cols[i % 4].caption(key)
            cols[i % 4].write(params[key])
        st.caption(
            "　 /　 ".join(f"{k}　{params[k]}" for k in ["Pearson IC", "IC 半衰期", "并行进程数"])
        )
    detail(root, row.rename(lambda col: col.removeprefix(period + "_")), period)


def experiment_compare(choices):
    st.title("实验对比")
    st.caption("按因子批次与研报区分同名因子。仅使用已保存的成功结果，不会启动回测。")
    if not choices:
        st.info("暂无已保存的回测结果。")
        return
    if st.session_state.get("queue_compare"):
        if st.button("返回全部历史实验"):
            st.session_state.pop("queue_compare")
            st.rerun()
        choices = {p: choices[p] for p in st.session_state.queue_compare if p in choices}
        if not choices:
            st.info("本批实验文件已不可用。")
            return
        st.caption("仅显示本次批量任务的结果，含复用的历史实验。")
    batch = st.selectbox("因子批次", sorted({result_batch(Path(p)) for p in choices}, reverse=True))
    records = successful_runs(choices, batch)
    eligible = [key for key, runs in records.items() if len(runs) >= 2]
    if not eligible:
        st.info("当前批次暂无成功回测两次及以上的因子。")
        return
    keys = sorted(eligible, key=lambda key: (-len(records[key]), key))
    # 同名因子仍按研报分开统计，显示时只用序号区分。
    options = {}
    labels_seen = {}
    for key in keys:
        label = key[0]
        options[key] = label
        labels_seen[label] = labels_seen.get(label, 0) + 1
        if labels_seen[label] > 1:
            options[key] = f"{label}（同名 {labels_seen[label]}）"
    factor = st.selectbox("选择因子", keys, format_func=options.get)
    runs = records[factor]
    selected, labels = comparison_picker(runs, batch, factor)
    if not labels:
        return
    if len(selected) < 2:
        st.info("请至少选择两次回测。")
        return
    available = {
        period: [
            p
            for p in selected
            if pd.notna(runs[p].get(period + "_开始")) and pd.notna(runs[p].get(period + "_结束"))
        ]
        for period in PERIODS
    }
    periods = [period for period, paths in available.items() if paths]
    if not periods:
        st.warning("所选记录没有可用的样本区间。")
        return
    period = st.radio("对比区间", periods, format_func=PERIODS.get, horizontal=True)
    valid = available[period]
    params = pd.DataFrame({labels[p]: run_parameters(Path(p), runs[p], period) for p in selected})
    data = pd.DataFrame({labels[p]: runs[p].filter(regex=f"^{period}_") for p in valid}).T
    data.columns = data.columns.str.removeprefix(period + "_")
    data.index.name = "实验"
    if len(data[["开始", "结束"]].drop_duplicates()) > 1:
        st.warning("实际回测日期不同，以下指标按各自有效区间统计。")
    if params.loc["调仓与持有期", data.index].nunique() > 1:
        st.caption("调仓间隔同时决定滚动 IC 的持有期，各次 IC 对应的收益期限不同。")
    fields = [
        "多空年化",
        "最大回撤",
        "夏普",
        "RankIC",
        "日ICIR",
        "Calmar",
        "多空累计",
        "年化波动",
        "原始RankIC",
        "IC为正占比",
        "IC天数",
        "交易日数",
    ]
    groups = sorted([k for k in data if re.fullmatch(r"G\d+年化", k)], key=lambda x: int(x[1:-2]))
    fields = [k for k in fields + groups if k in data and data[k].notna().any()]

    def fmt(k):
        if k in groups or k in ["多空年化", "多空累计", "最大回撤", "年化波动", "IC为正占比"]:
            return ".2%"
        return ".0f" if k in ["IC天数", "交易日数"] else ".4f"

    if fields:
        left, right = st.columns(2)
        for i, col in enumerate([left, right]):
            with col:
                k = st.selectbox(
                    "对比指标",
                    fields,
                    index=(
                        0 if not i else fields.index("RankIC") if "RankIC" in fields else len(fields) - 1
                    ),
                    key=f"compare_metric_{i}",
                )
                fig = px.bar(
                    data.dropna(subset=[k]).reset_index(),
                    x="实验",
                    y=k,
                    color="实验",
                    text_auto=fmt(k),
                    color_discrete_sequence=["#13877c", "#5981bf", "#d59048", "#9b6aa8"],
                )
                fig.update_layout(showlegend=False)
                fig.update_xaxes(title=None)
                fig.update_yaxes(title=None, tickformat=".1%" if "%" in fmt(k) else None)
                fig.update_traces(textposition="outside", cliponaxis=False)
                chart(fig, 275, key=f"exp_plot_{i}")
    a, b, c = st.tabs(["绩效与 IC", "参数差异", "分组收益"])
    with a:
        summary = data[["开始", "结束"] + fields].T
        for k in fields:
            summary.loc[k] = data[k].map(lambda v: "—" if pd.isna(v) else format(v, fmt(k)))
        summary = summary.reindex(columns=params.columns).fillna("—")
        st.dataframe(summary, width="stretch", height="content")
    with b:
        diff = params.nunique(axis=1) > 1
        st.caption("未记录表示原报告没有保存该参数，不能据此判定设置不同。")
        only = st.checkbox("只看显示值不同的参数")
        st.dataframe(params[diff] if only else params, width="stretch", height="content")
    with c:
        if groups:
            if params.loc["分组数量", data.index].nunique() > 1:
                st.warning("分组数不同，相同编号的分组覆盖范围可能不同。")
            melted = (
                data[groups].reset_index().melt(id_vars="实验", var_name="分组", value_name="年化收益")
            )
            melted = melted.dropna(subset=["年化收益"])
            fig = px.bar(melted, x="分组", y="年化收益", color="实验", barmode="group")
            fig.update_yaxes(tickformat=".1%")
            chart(fig, 360)
    metadata = pd.DataFrame(
        {labels[p]: experiment_info(Path(p), read_config(experiment_folder(Path(p)))) for p in selected}
    )
    export = pd.concat(
        [
            metadata.loc[["实验名称", "完整名称", "运行时间", "备注", "实验ID"]],
            params,
            data.T.reindex(columns=params.columns).fillna("—"),
        ]
    )
    st.download_button(
        "导出实验对比", export.to_csv(index_label="项目").encode("utf-8-sig"), "实验对比.csv", "text/csv"
    )


def sidebar_config(info, cfg, ok):
    """用所选实验保存的参数展示配置，区间统计随样本选择变化。"""
    params = cfg["params"]

    def percent(rate):
        return f"{rate * 100:.6f}".rstrip("0").rstrip(".") + "%"

    def section(title, rows):
        lines = "".join(
            f"<div><dt>{escape(label)}</dt><dd>{escape(str(value))}</dd></div>" for label, value in rows
        )
        return f"<section><h5>{title}</h5><dl>{lines}</dl></section>"

    sections = [
        section(
            "组合设置",
            [
                ("调仓与 IC 持有期", f"{params['position-time']} 个交易日"),
                ("分组数量", f"{params['groups']} 组"),
                ("中性化", MODES.get(params.get("neutralize"), "未记录")),
                ("基准指数", "沪深 300" if info["基准"] == "CSI300" else info["基准"]),
            ],
        ),
        section(
            "回测样本",
            [
                ("回测范围", RANGES.get(params.get("duration"), info["回测范围"])),
                ("样本划分", "样本内 / 样本外" if params.get("split-date") else "全样本"),
                ("样本外起始日", info["分界日"]),
                ("本区间有效因子", f"{len(ok)} / {info['因子数量']}"),
            ],
        ),
        section(
            "单边交易成本",
            [
                ("滑点", percent(params["slippage"])),
                ("手续费", percent(params["commission"])),
                ("合计", percent(params["slippage"] + params["commission"])),
            ],
        ),
        section(
            "分析与运行",
            [
                ("IC 方法", "RankIC + Pearson" if params.get("pearson") else "RankIC"),
                ("IC 衰减与半衰期", "开启" if params.get("half-life") else "关闭"),
                ("并行进程设置", params.get("workers", "未记录")),
                ("因子批次", cfg["batch"]),
            ],
        ),
    ]
    st.html(
        """
    <style>
    .run-spec{border:1px solid rgba(128,144,160,.31);border-radius:12px;
      background:rgba(128,144,160,.045);font-size:13px;font-variant-numeric:tabular-nums}
    .run-spec header.run-head{position:static;background:rgba(34,170,155,.10);
      padding:12px 13px;border-radius:12px 12px 0 0}
    .run-spec .run-head b{display:block;font-size:15px;margin-bottom:3px}
    .run-spec .run-head span{font-size:12px;opacity:.78}
    .run-spec section{margin:0 13px;padding:11px 0}
    .run-spec section+section{border-top:1px solid rgba(128,144,160,.24)}
    .run-spec section h5{font-size:13px;font-weight:650;margin:0 0 6px;padding:0}
    .run-spec dl{margin:0;padding:0}
    .run-spec dl div{display:flex;align-items:baseline;justify-content:space-between;
      gap:6px;padding:3px 0;flex-wrap:wrap}
    .run-spec dt{font-weight:400;opacity:.72}
    .run-spec dd{margin:0 0 0 auto;text-align:right;font-weight:550;overflow-wrap:anywhere}
    </style>
    """
        + '<div class="run-spec"><header class="run-head"><b>当前实验配置</b><span>'
        + escape(info["运行时间"])
        + " · "
        + str(info["因子数量"])
        + " 个因子</span></header>"
        + "".join(sections)
        + "</div>"
    )


def render_backtest():
    """渲染回测二级导航，首次进入时兼容旧看板链接和研报页批次跳转。"""
    incoming = st.session_state.pop("incoming_batch", None)
    if incoming:
        st.session_state.nav = "自定义回测"
        st.session_state.pop("pending_result", None)
        if not active_single():
            st.session_state.pop("running_folder", None)
        target = BASE / "factor_result" / incoming
        if BATCH_PATTERN.fullmatch(incoming) and target.is_dir():
            st.session_state.bt_source = target
        else:
            st.warning("指定批次已不可用，请重新选择因子批次。")
    if "nav" not in st.session_state:
        if st.query_params.get("page") == "batch":
            st.session_state.bt_mode_select = "批量回测"
        st.session_state.nav = {"compare": "实验对比", "detail": "单因子分析"}.get(
            st.query_params.get("page"), "自定义回测"
        )
    pending = st.session_state.pop("pending_result", None)
    if pending:
        selected, notice, diagnostic = pending
        st.session_state.nav = "回测诊断" if diagnostic else "因子总览"
        st.session_state.active_report = selected
        st.session_state.pop("detail_target", None)
    with st.sidebar:
        page = st.radio("页面", PAGES, key="nav", label_visibility="collapsed")
        job = batch_slot()["job"]
        if (
            "running_folder" in st.session_state or active_single() or (job and job["thread"].is_alive())
        ) and page != "自定义回测":
            st.info("已有回测任务，请返回自定义回测查看进度。")
    if page == "自定义回测":
        run_panel()
        return
    if page == "单因子分析":
        st.sidebar.button("刷新结果")
        single_history(report_choices())
        return
    if page == "实验对比":
        st.sidebar.button("刷新结果")
        experiment_compare(report_choices())
        return
    with st.sidebar:
        st.divider()
        st.button("刷新结果", width="stretch")
        choices = report_choices()
        if not choices:
            st.info("还没有可用报告，请进入自定义回测。")
            return
        visible = experiment_list(
            choices, "report", pinned=selected if pending else None, show_filters=False
        )
        if not visible:
            return
        if st.session_state.get("active_report") not in visible:
            st.session_state.active_report = next(iter(visible))
        display = {p: f"{r['实验名称']} · {r['运行时间']}" for p, r in visible.items()}
        root = Path(
            st.selectbox("回测实验", list(visible), format_func=display.get, key="active_report")
        )
        info = visible[str(root)]
        cfg = read_config(experiment_folder(root))
        try:
            df = pd.read_csv(root / "因子汇总.csv", dtype={"研报ID": str, "因子": str})
        except (ValueError, OSError) as error:
            st.error(f"无法读取因子汇总，请刷新重试。{error}")
            return
        options = [p for p in PERIODS if p + "_多空年化" in df]
        period = st.selectbox("样本区间", options or ["Full"], format_func=PERIODS.get)
        ok = load_rows(df, period)
        sidebar_config(info, cfg, ok)
        with st.expander("完整参数与因子清单"):
            show_experiment(info)
            st.json(cfg["params"])
            st.write([Path(f).name.removesuffix(SUFFIX) for f in cfg["files"]])
        if not ok.empty:
            st.caption(f"批次最晚有效信号日　{df.最后信号日.dropna().max()}")
    if pending:
        (st.warning if diagnostic else st.success)(notice)
    st.title(page)
    st.caption(info["实验名称"] + "　/　" + info["运行时间"])
    if page == "回测诊断":
        diagnostics(df, root)
    elif page == "因子总览":
        overview(df, ok)
    elif ok.empty:
        st.info("当前区间没有可用的回测结果。")
    else:
        compare(ok)
