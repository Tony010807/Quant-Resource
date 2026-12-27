"""看板任务的逐篇状态。工作进程只标记实际开工，父进程发布状态和已结束日志。"""
import shutil
import sys

from initiate.resume_state import write_json


def _run_marked(marker, phase, worker, *args, **kwargs):
    # ProcessPoolExecutor 的提交和 Future.running() 均可能早于真正开工。
    try:
        marker.write_text(phase, encoding="utf-8")
    except OSError as exc:
        print(f"研报开工标记未写入：{exc}", file=sys.stderr, flush=True)
    return worker(*args, **kwargs)


class ReportTracker:
    """每次任务独立保存记录，续跑或重算写入同一批次时不会覆盖旧任务的快照。"""

    def __init__(self, progress_file):
        self.folder = progress_file.parent if progress_file else None
        self.states = {}

    def register(self, log_dir, titles):
        if not self.folder:
            return
        self.log_dir = log_dir
        self.states = {
            name: {"title": title, "status": "等待中", "detail": ""}
            for name, title in titles.items()
        }
        try:
            for subdir in ("active", "report_logs"):
                (self.folder / subdir).mkdir(exist_ok=True)
        except OSError as exc:
            print(f"逐篇进度目录创建失败：{exc}", file=sys.stderr, flush=True)
        self.flush()

    def flush(self):
        if self.states:
            try:
                write_json(self.folder / "report_states.json", self.states)
            except OSError as exc:
                print(f"逐篇进度未写入：{exc}", file=sys.stderr, flush=True)

    def _marker(self, name):
        return self.folder / "active" / f"{name}.txt"

    def _clear(self, name):
        try:
            self._marker(name).unlink(missing_ok=True)
        except OSError as exc:
            print(f"研报开工标记未移除：{exc}", file=sys.stderr, flush=True)

    def submit(self, pool, name, phase, worker, *args, **kwargs):
        if not self.folder:
            return pool.submit(worker, *args, **kwargs)
        if phase == "计算中":
            self._clear(name)
            self.states[name].update(status="待计算", detail="已进入计算队列")
        return pool.submit(_run_marked, self._marker(name), phase, worker, *args, **kwargs)

    def generated(self, name, result):
        """按研报日志的汇总口径保存生成计数，续跑时包含保留的代码。"""
        if not self.folder:
            return
        if result is None or result.get("worker_error"):
            # 生成进程异常时只确认一次错误，不能把回退使用的旧代码算成本次生成。
            self.states[name].update(generated=None, generation_failed=1, generation_skipped=None)
            return
        self.states[name].update(
            generated=len(result["factors"]),
            generation_failed=len(result.get("errors") or []),
            generation_skipped=len(result.get("skipped_factors") or []),
        )

    def finish(self, name, status, detail, **counts):
        if not self.folder:
            return
        # 在公布终态前复制，不使用硬链接，确保重新生成时旧日志仍可回看。
        path = self.log_dir / f"{name}.log"
        dest = self.folder / "report_logs" / path.name
        try:
            if path.is_file():
                temp = dest.with_suffix(".tmp")
                shutil.copyfile(path, temp)
                temp.replace(dest)
        except OSError as exc:
            print(f"研报日志快照未保存：{exc}", file=sys.stderr, flush=True)
        self.states[name].update(status=status, detail=detail, **counts)
        self._clear(name)

    def calculated(self, name, completed, failed, reused, issue=""):
        counts = dict(calculated=completed, calculation_failed=failed, reused=reused)
        if failed or issue:
            status = "部分完成" if completed or reused else "失败"
        elif completed:
            status = "已完成"
        elif reused:
            status = "已复用"
        else:
            return self.finish(name, "无可用因子", "生成已结束，没有可计算的因子", **counts)
        detail = f"计算成功 {completed} 个，复用 {reused} 个，失败 {failed} 个"
        self.finish(name, status, f"{issue}。{detail}" if issue else detail, **counts)

    def close(self):
        # 行情失败、输入校验错误或进程异常时，未处理研报不再显示为排队中。
        for name, row in self.states.items():
            if row["status"] in {"等待中", "待计算"}:
                if self._marker(name).is_file() or row["status"] == "待计算":
                    self.finish(name, "已中断", "任务提前结束，请查看任务日志")
                else:
                    row.update(status="已跳过", detail="任务提前结束，本篇未启动")
        self.flush()
