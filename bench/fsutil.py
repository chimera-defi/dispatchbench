"""File reads shared by the harness and the grader."""
import io
import os
import stat


def _refuse_symlinked_parents(path):
    p = path if os.path.isabs(path) else os.path.join(os.getcwd(), path)
    drive, tail = os.path.splitdrive(p)
    acc = drive + os.sep
    parts = [part for part in tail.split(os.sep) if part and part != "."]
    for part in parts[:-1]:
        if part == "..":
            acc = os.path.dirname(acc)
            continue
        acc = os.path.join(acc, part)
        if os.path.islink(acc):
            raise OSError(f"refusing to read through symlinked directory {acc}")
    cur = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.islink(cur):
            raise OSError(f"refusing to read through symlinked directory {cur}")
        parent = os.path.dirname(cur)
        if parent == cur:
            return
        cur = parent


def read_regular(path, binary=False):
    """Read a regular file only, refusing symlinks and hard links and never blocking on a FIFO."""
    _refuse_symlinked_parents(path)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:
            raise OSError("refusing to read a linked or non-regular file")
        with os.fdopen(fd, "rb" if binary else "r", encoding=None if binary else "utf-8") as f:
            fd = None
            return f.read()
    finally:
        if fd is not None:
            try: os.close(fd)
            except OSError: pass


def jsonl_lines(text):
    """Split JSONL text on real line endings, keeping Unicode separators inside JSON strings."""
    return io.StringIO(text, newline=None).readlines()
