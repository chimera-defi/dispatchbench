"""Trusted pytest receipt writer; launched with isolated Python outside the candidate repo."""
import json, os, site, stat, sys
sys.path.append(site.getusersitepackages())  # trusted harness installation, even under -I
import pytest


class Receipt:
    def __init__(self): self.collected = []; self.reports = []; self.deselected = []
    def pytest_collection_finish(self, session): self.collected = [i.nodeid for i in session.items]
    def pytest_deselected(self, items): self.deselected += [i.nodeid for i in items]
    def pytest_runtest_logreport(self, report):
        self.reports.append(dict(id=report.nodeid, when=report.when, outcome=report.outcome, xfail=hasattr(report, "wasxfail")))


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: pytest_runner.py SOURCE OUTPUT [pytest args...]", file=sys.stderr); raise SystemExit(2)
    source, output, *args = sys.argv[1:]
    nonce = sys.stdin.readline().strip() if sys.stdin else ""
    sys.argv = ["pytest", *args]
    output = os.path.abspath(output)
    out_dir, out_name = os.path.split(output)
    try:
        out_dir_fd = os.open(out_dir, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError as exc:
        print(f"pytest_runner: cannot open output directory {out_dir}: {exc}", file=sys.stderr); raise SystemExit(1)
    sys.path.insert(0, source)  # import the submitted package, never candidate pytest configuration
    receipt = Receipt()
    code = pytest.main(args, plugins=[receipt])
    # Candidate code runs in this process and controls output. Refuse to write
    # through a symlink or hard link, and write via the directory fd with an
    # atomic replace so a swapped path cannot redirect the trusted write.
    data = dict(collected_ids=receipt.collected, reports=receipt.reports, deselected=receipt.deselected, nonce=nonce)
    try:
        st = os.stat(out_name, dir_fd=out_dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        st = None
    if st is not None and (not stat.S_ISREG(st.st_mode) or st.st_nlink > 1):
        data = dict(collected_ids=[], reports=[], deselected=[], nonce=None)
        code = 1
    for _ in range(100):
        tmp = f".{out_name}.{os.getpid()}.{os.urandom(8).hex()}.tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=out_dir_fd)
            break
        except FileExistsError:
            continue
    else:
        raise OSError("cannot create a temporary receipt file")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    os.replace(tmp, out_name, src_dir_fd=out_dir_fd, dst_dir_fd=out_dir_fd)
    sys.exit(code)
