"""同目录预备所有文件，逐一替换，失败时按逆序恢复。"""
from contextlib import ExitStack
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory


def publish(files):
    paths = [dst.resolve() for _, dst in files]
    if len(paths) != len(set(paths)):
        raise ValueError("输出路径冲突")
    staged, done = [], []
    with ExitStack() as stack:
        for src, dst in files:
            if dst.is_symlink() or (dst.exists() and not dst.is_file()):
                raise ValueError("输出目标不是普通文件 " + str(dst))
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = Path(stack.enter_context(TemporaryDirectory(dir=dst.parent, prefix=".publish-")))
            shutil.copy2(src, tmp / "new")
            if dst.exists():
                shutil.copy2(dst, tmp / "old")
            staged.append((tmp, dst))
        try:
            for tmp, dst in staged:
                os.replace(tmp / "new", dst)
                done.append((tmp, dst))
        except BaseException:
            for tmp, dst in reversed(done):
                if (tmp / "old").exists():
                    os.replace(tmp / "old", dst)
                else:
                    dst.unlink(missing_ok=True)
            raise
