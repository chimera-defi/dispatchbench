"""Trusted pytest receipt writer; launched with isolated Python outside the candidate repo."""
import json, os, site, stat, sys
sys.path.append(site.getusersitepackages())  # trusted harness installation, even under -I
import pytest


def main():
    # Trusted references and integrity pins, captured in locals before any candidate code can run.
    _dump, _fdopen, _replace, _stat, _open, _sysexit = json.dump, os.fdopen, os.replace, os.stat, os.open, sys.exit
    import _pytest.runner as _prunner
    pin_testreport = _prunner.TestReport.from_item_and_call.__func__
    pin_callinfo = _prunner.CallInfo.from_call.__func__
    import _pytest.skipping as _pskipping
    pin_xfail = _pskipping.evaluate_xfail_marks
    from _pytest.outcomes import Skipped, XFailed
    import _pytest.nodes as _pnodes
    from _pytest._code.code import ExceptionInfo
    pin_call_excinfo = _prunner.CallInfo.__dict__.get("excinfo")
    pin_call_when = _prunner.CallInfo.__dict__.get("when")
    pin_excinfo_value = ExceptionInfo.__dict__.get("value")
    pin_node_nodeid = _pnodes.Node.__dict__.get("nodeid")
    import weakref
    pin_callinfo_init = _prunner.CallInfo.__init__
    trusted_calls = {}

    def record_callinfo(instance, *args, **kwargs):
        pin_callinfo_init(instance, *args, **kwargs)
        trusted_calls[id(instance)] = (weakref.ref(instance), instance.when, instance.excinfo)

    _prunner.CallInfo.__init__ = record_callinfo

    class Receipt:
        def __init__(self):
            self.collected = []; self.deselected = []
            self._truth = []; self._appends = 0
            self.tamper = False

        def pytest_collection_finish(self, session): self.collected = [i.nodeid for i in session.items]
        def pytest_deselected(self, items): self.deselected += [i.nodeid for i in items]

        @pytest.hookimpl(hookwrapper=True)
        def pytest_runtest_makereport(self, item, call):
            # Candidate code runs in this process and may forge TestReport outcomes;
            # record the phase truth from the CallInfo exception instead of the report.
            # Snapshot the truth before yielding so a later hook cannot swap it.
            when = call.when
            exc = call.excinfo
            xf = None
            if _pskipping.evaluate_xfail_marks is pin_xfail:
                try:
                    xf = pin_xfail(item)
                except BaseException:
                    xf = None
            active = xf is not None
            strict = bool(xf.strict) if active else False
            raises = xf.raises if active else None
            value = getattr(exc, "value", None) if exc is not None else None
            outcome = yield
            recorded = trusted_calls.pop(id(call), None)
            if _prunner.TestReport.from_item_and_call.__func__ is not pin_testreport \
                    or _prunner.CallInfo.from_call.__func__ is not pin_callinfo \
                    or _prunner.CallInfo.__init__ is not record_callinfo \
                    or _pskipping.evaluate_xfail_marks is not pin_xfail \
                    or _prunner.CallInfo.__dict__.get("excinfo") is not pin_call_excinfo \
                    or _prunner.CallInfo.__dict__.get("when") is not pin_call_when \
                    or ExceptionInfo.__dict__.get("value") is not pin_excinfo_value \
                    or _pnodes.Node.__dict__.get("nodeid") is not pin_node_nodeid \
                    or recorded is None or recorded[0]() is not call \
                    or recorded[1] != call.when or recorded[2] is not call.excinfo \
                    or call.excinfo is not exc or call.when != when:
                self.tamper = True
            already_skipped = exc is not None and isinstance(value, (Skipped, XFailed))
            if exc is not None:
                if already_skipped:
                    outcome_when = "skipped"
                elif active:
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
                elif outcome_when == "skipped" and not already_skipped:
                    xfail = True
            self._truth.append(dict(id=item.nodeid, when=when, outcome=outcome_when, xfail=xfail))
            self._appends += 1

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
            or _prunner.TestReport.from_item_and_call.__func__ is not pin_testreport \
            or _prunner.CallInfo.from_call.__func__ is not pin_callinfo \
            or _prunner.CallInfo.__init__ is not record_callinfo \
            or _pskipping.evaluate_xfail_marks is not pin_xfail \
            or _prunner.CallInfo.__dict__.get("excinfo") is not pin_call_excinfo \
            or _prunner.CallInfo.__dict__.get("when") is not pin_call_when \
            or ExceptionInfo.__dict__.get("value") is not pin_excinfo_value \
            or _pnodes.Node.__dict__.get("nodeid") is not pin_node_nodeid:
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
    with _fdopen(fd, "w") as f:
        _dump(data, f)
    _replace(tmp, out_name, src_dir_fd=out_dir_fd, dst_dir_fd=out_dir_fd)
    _sysexit(code)


if __name__ == "__main__":
    main()
