"""Trusted pytest receipt writer; launched with isolated Python outside the candidate repo."""
import json, os, site, stat, sys
sys.path.append(site.getusersitepackages())  # trusted harness installation, even under -I
import pytest

# Trusted references and integrity pins, captured before any candidate code can run.
_dump = json.dump
_replace = os.replace
_stat = os.stat
_open = os.open
_sysexit = sys.exit
import _pytest.runner as _prunner
_PIN_TESTREPORT_FROM_CALL = _prunner.TestReport.from_item_and_call.__func__
_PIN_CALLINFO_FROM_CALL = _prunner.CallInfo.from_call.__func__
import _pytest.skipping as _pskipping
_PIN_XFAIL_EVAL = _pskipping.evaluate_xfail_marks
from _pytest.outcomes import Skipped, XFailed


class Receipt:
    def __init__(self):
        self.collected = []; self.deselected = []
        self._truth = []; self._appends = 0
        self._seen = set(); self.tamper = False

    def pytest_collection_finish(self, session): self.collected = [i.nodeid for i in session.items]
    def pytest_deselected(self, items): self.deselected += [i.nodeid for i in items]

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        # Candidate code runs in this process and may forge TestReport outcomes;
        # record the phase truth from the CallInfo exception instead of the report.
        outcome = yield
        if _prunner.TestReport.from_item_and_call.__func__ is not _PIN_TESTREPORT_FROM_CALL \
                or _prunner.CallInfo.from_call.__func__ is not _PIN_CALLINFO_FROM_CALL \
                or _pskipping.evaluate_xfail_marks is not _PIN_XFAIL_EVAL:
            self.tamper = True
        when = call.when
        key = (item.nodeid, when)
        if key in self._seen:
            self.tamper = True
        self._seen.add(key)
        exc = call.excinfo
        xf = None
        if _pskipping.evaluate_xfail_marks is _PIN_XFAIL_EVAL:
            try:
                xf = _PIN_XFAIL_EVAL(item)
            except BaseException:
                xf = None
        active = xf is not None
        strict = bool(xf.strict) if active else False
        raises = xf.raises if active else None
        run_off = active and xf.run is False
        value = getattr(exc, "value", None) if exc is not None else None
        already_skipped = exc is not None and isinstance(value, (Skipped, XFailed))
        if exc is not None:
            if already_skipped:
                outcome_when = "skipped"
            elif active and not run_off:
                if raises is None:
                    outcome_when = "skipped"
                else:
                    try:
                        matched = isinstance(value, raises) if isinstance(raises, (type, tuple)) else raises.matches(value)
                    except BaseException:
                        matched = False
                    outcome_when = "skipped" if matched else "failed"
            else:
                outcome_when = "failed"
        else:
            outcome_when = "passed"
            if active and when == "call" and strict:
                outcome_when = "failed"
        xfail = False
        if isinstance(value, XFailed):
            xfail = True
        elif active:
            if outcome_when == "passed" and when == "call":
                xfail = True
            elif outcome_when == "skipped":
                if run_off:
                    xfail = True
                elif not already_skipped:
                    xfail = True
        self._truth.append(dict(id=item.nodeid, when=when, outcome=outcome_when, xfail=xfail))
        self._appends += 1


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: pytest_runner.py SOURCE OUTPUT [pytest args...]", file=sys.stderr); raise SystemExit(2)
    source, output, *args = sys.argv[1:]
    nonce = sys.stdin.readline().strip() if sys.stdin else ""
    sys.argv = ["pytest", *args]
    output = os.path.abspath(output)
    out_dir, out_name = os.path.split(output)
    try:
        out_dir_fd = _open(out_dir, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError as exc:
        print(f"pytest_runner: cannot open output directory {out_dir}: {exc}", file=sys.stderr); raise SystemExit(1)
    sys.path.insert(0, source)  # import the submitted package, never candidate pytest configuration
    receipt = Receipt()
    code = pytest.main(args, plugins=[receipt])
    if receipt.tamper or len(receipt._truth) != receipt._appends \
            or _prunner.TestReport.from_item_and_call.__func__ is not _PIN_TESTREPORT_FROM_CALL \
            or _prunner.CallInfo.from_call.__func__ is not _PIN_CALLINFO_FROM_CALL \
            or _pskipping.evaluate_xfail_marks is not _PIN_XFAIL_EVAL:
        receipt._truth = []; receipt.collected = []; receipt.deselected = []
        code = 1
    # Candidate code runs in this process and controls output. Refuse to write
    # through a symlink or hard link, and write via the directory fd with an
    # atomic replace so a swapped path cannot redirect the trusted write.
    data = dict(collected_ids=list(receipt.collected), reports=list(receipt._truth), deselected=list(receipt.deselected), nonce=nonce)
    try:
        st = _stat(out_name, dir_fd=out_dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        st = None
    if st is not None and (not stat.S_ISREG(st.st_mode) or st.st_nlink > 1):
        data = dict(collected_ids=[], reports=[], deselected=[], nonce=None)
        code = 1
    for _ in range(100):
        tmp = f".{out_name}.{os.getpid()}.{os.urandom(8).hex()}.tmp"
        try:
            fd = _open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=out_dir_fd)
            break
        except FileExistsError:
            continue
    else:
        raise OSError("cannot create a temporary receipt file")
    with os.fdopen(fd, "w") as f:
        _dump(data, f)
    _replace(tmp, out_name, src_dir_fd=out_dir_fd, dst_dir_fd=out_dir_fd)
    _sysexit(code)