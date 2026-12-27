"""File reads shared by the harness and the grader."""
import io
import os
import stat


def read_regular(path, binary=False):
    """Read a regular file only, refusing symlinks and hard links and never blocking on a FIFO."""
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
