"""行情文件成套发布。调用方从恢复旧事务到发布结束始终持有共享行情锁。"""
import json
import os
import shutil
import time
from pathlib import Path


_ORDER = ("basic_data.parquet", "csi300.parquet", "market_sync.json")
_UNDO = ".market_publication"


def _cleanup(undo):
    # 只清理发布器自己的备份，目录中出现未知内容时保留并报错。
    for name in (*_ORDER, "pending.tmp", "restore.tmp"):
        (undo / name).unlink(missing_ok=True)
    undo.rmdir()


def _backup(source, dest):
    # 行情只做文件替换，硬链接可保留原文件而无需再拷贝整份行情。
    try:
        os.link(source, dest)
    except OSError:
        shutil.copy2(source, dest)


def _replace(source, target):
    # Windows 上目标文件可能恰好被看板短暂打开读取页脚。
    for delay in (0.05, 0.1, 0.2, 0.4):
        try:
            return source.replace(target)
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            time.sleep(delay)
    return source.replace(target)


def recover_publication(directory: Path, report=print):
    """恢复未提交的一组文件。恢复中途退出也可重试，直到全部恢复才移除标记。"""
    directory = Path(directory)
    undo = directory / _UNDO
    pending = undo / "pending.json"
    if not undo.exists():
        return False
    if undo.is_symlink() or not undo.is_dir():
        raise OSError(f"行情恢复目录异常：{undo}")
    if not pending.exists():
        # 备份还没做完或已提交、未清理，此时不能动正式文件。
        _cleanup(undo)
        return False

    originals = json.loads(pending.read_text(encoding="utf-8"))
    if not isinstance(originals, dict) or not originals or any(
        name not in _ORDER or not isinstance(existed, bool) for name, existed in originals.items()
    ):
        raise ValueError(f"行情恢复记录无效，已保留备份：{pending}")

    errors = []
    for name, existed in originals.items():
        target, backup = directory / name, undo / name
        try:
            if not existed:
                target.unlink(missing_ok=True)
            elif not target.exists() or not backup.samefile(target):
                temp = undo / "restore.tmp"
                temp.unlink(missing_ok=True)
                _backup(backup, temp)
                _replace(temp, target)
        except OSError as exc:
            # 一个文件被占用时仍应尽量恢复其余文件，保留全部备份供下次重试。
            errors.append(f"{name} {exc}")
    if errors:
        raise OSError(f"行情回滚未完成，已保留备份 {undo}。请解除占用后重试。{'，'.join(errors)}")
    pending.unlink()
    _cleanup(undo)
    report("行情发布未完成，已恢复发布前的行情文件和同步记录。")
    return True


def publish_files(directory: Path, staged: Path, filenames: list[str], report=print):
    """备份后依次替换变更文件，最后提交同步记录。未列出的文件不改写。"""
    directory, staged = Path(directory), Path(staged)
    if not filenames:
        return
    if set(filenames) - set(_ORDER) or directory.resolve() == staged.resolve():
        raise ValueError("行情发布文件名或暂存路径无效。")
    names = [name for name in _ORDER if name in filenames]
    for name in names:
        if not (staged / name).is_file() or (staged / name).is_symlink() or (directory / name).is_symlink():
            raise ValueError(f"行情文件缺失或路径异常：{name}")

    undo = directory / _UNDO
    undo.mkdir()
    pending = undo / "pending.json"
    try:
        originals = {name: (directory / name).exists() for name in names}
        for name, existed in originals.items():
            if existed:
                _backup(directory / name, undo / name)
        # pending.json 出现后，直到它被移除为止，任何中断都按未提交处理。
        with (undo / "pending.tmp").open("x", encoding="utf-8") as journal:
            json.dump(originals, journal)
            journal.flush()
            os.fsync(journal.fileno())
        (undo / "pending.tmp").rename(pending)
        for name in names:
            _replace(staged / name, directory / name)
        pending.unlink()
    except BaseException:
        recover_publication(directory, report)
        raise
    try:
        _cleanup(undo)
    except OSError as exc:
        report(f"行情已提交，备份目录将在下次更新时清理：{exc}")
