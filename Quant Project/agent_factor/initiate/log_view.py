"""看板的只读日志视图。每次读取后立即关文件，便于后台继续写入。"""
import streamlit as st


def read_log(path):
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def log_view(text, filename, key, *, live=False, empty="暂无日志"):
    if not text:
        st.caption(empty)
        return
    # 展示全文，限制的是可视高度。运行期间跟随末尾，已结束的日志可以从头阅读。
    height = 350 if live or len(text) > 1800 or text.count("\n") > 14 else "content"
    with st.container(height=height, border=False, autoscroll=live, key=f"log_body_{key}"):
        st.code(text, language=None, wrap_lines=True)
    st.download_button("下载当前日志" if live else "下载完整日志", text, file_name=filename,
                       mime="text/plain", key=f"log_download_{key}", on_click="ignore")
