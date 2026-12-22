"""Atomic private file writes that never follow or truncate a symlink/hardlink target."""
import os
import stat
import tempfile


def write_atomic(path, data, mode=0o600):
    """Write data to path by atomic replace, so an existing link at path is replaced, not followed."""
    path = os.path.abspath(path)
    text = isinstance(data, str)
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp",
                               dir=os.path.dirname(path), text=text)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w" if text else "wb") as out:
            fd = None
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    except BaseException:
        if fd is not None:
            try: os.close(fd)
            except OSError: pass
        try: os.unlink(tmp)
        except OSError: pass
        raise


def read_regular_text(path):
    """Read a regular, single-link file without following symlinks or blocking on FIFOs."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:
            raise OSError("refusing to read a linked or non-regular file")
        with os.fdopen(fd) as src:
            fd = None
            return src.read()
    finally:
        if fd is not None:
            try: os.close(fd)
            except OSError: pass
