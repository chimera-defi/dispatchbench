"""Grade Inkling replies on the host with the harness extractor and the frozen grader (PLAN.md deviation 38).

  python3 -m tools.inkling_grade new REPLIES CONFIG CONTEXT OUTPUT   # replies saved by results/inkling/colab_gen.py
  python3 -m tools.inkling_grade old                                 # re-grade the saved raw text of the earlier rows; writes nothing

The earlier runner took only a fenced block and called anything else no_code; the harness grades the whole text when there is no fence."""
import glob, hashlib, json, math, os, sys

from bench import grade, grade_all, problems, run
from bench.fsutil import jsonl_lines

ROOT = run.ROOT
OLD = [("results/2026-11-22-inkling-function.jsonl", "results/inkling/raw-primary"),
       ("results/2026-11-25-inkling-colab-l4-function.jsonl", "results/inkling/colab-l4"),
       ("results/2026-11-22-inkling-retry-function.jsonl", None)]
RETRY_RAW = {"inkling2mini-medium16k": "results/inkling/raw-medium", "inkling2mini-low16k": "results/inkling/raw-low", "inkling2mini-default24k": "results/inkling/raw-def24"}


def grade_content(pid, content):
    code = grade_all.extract(content)
    return (grade.grade_text(pid, code) if code.strip() else {"outcome": "no_code", "detail": "empty completion"}), code


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def _confined(path, label):
    """Refuse paths that leave the checkout, absolute or by traversal."""
    real = os.path.realpath(os.path.abspath(path))
    root = os.path.realpath(ROOT)
    if real != root and not real.startswith(root + os.sep):
        raise SystemExit(f"inkling_grade: {label} must stay inside the checkout: {path}")
    return real


def new(folder, config, ctx, output):
    try:
        folder, output = os.fspath(folder), os.fspath(output)
    except TypeError:
        raise SystemExit("inkling_grade: REPLIES and OUTPUT must be paths")
    if not isinstance(folder, str) or not folder.strip():
        raise SystemExit("inkling_grade: REPLIES must not be empty")
    if not isinstance(config, str) or not config.strip():
        raise SystemExit("inkling_grade: CONFIG must not be empty")
    if not isinstance(output, str) or not output.strip():
        raise SystemExit("inkling_grade: OUTPUT must not be empty")
    folder = _confined(os.path.join(ROOT, folder), "REPLIES directory")
    if not os.path.isdir(folder):
        raise SystemExit(f"inkling_grade: replies directory not found: {folder}")
    output = os.path.abspath(os.path.join(ROOT, output))
    _confined(output, "OUTPUT")  # check only: write_rows must see an unresolved link to refuse it
    try:
        ctx = int(ctx)
    except (TypeError, ValueError):
        raise SystemExit(f"inkling_grade: CONTEXT must be an integer, got {ctx!r}")
    if ctx <= 0:
        raise SystemExit("inkling_grade: CONTEXT must be a positive integer")
    files = sorted(glob.glob(os.path.join(glob.escape(folder), "p*.json")))
    if not files:
        raise SystemExit(f"inkling_grade: no pNN.json reply files in {folder}")
    rows = []
    for fp in files:
        try:
            d = json.loads(run.read_regular(fp))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"inkling_grade: cannot read reply {fp}: {exc}")
        if not isinstance(d, dict):
            raise SystemExit(f"inkling_grade: malformed reply {fp}: reply is not a JSON object (expected a JSON object)")
        missing = [k for k in ("id", "ts", "wall_s", "max_tokens") if k not in d]
        if missing:
            raise SystemExit(f"inkling_grade: malformed reply {fp}: reply misses {', '.join(missing)}")
        pid = d.get("id")
        if not isinstance(pid, str) or pid not in problems.IDS:
            raise SystemExit(f"inkling_grade: malformed reply {fp}: unknown or missing problem id {pid!r}")
        if not isinstance(d.get("ts"), str) or not d["ts"]:
            raise SystemExit(f"inkling_grade: malformed reply {fp}: ts must be a non-empty string")
        if not _number(d.get("wall_s")):
            raise SystemExit(f"inkling_grade: malformed reply {fp}: wall_s must be a finite number; has a non-numeric wall_s")
        if not _number(d.get("max_tokens")):
            raise SystemExit(f"inkling_grade: malformed reply {fp}: max_tokens must be a finite number")
        if d.get("error") is not None and not isinstance(d.get("error"), str):
            raise SystemExit(f"inkling_grade: malformed reply {fp}: error must be a string or null")
        if d.get("reasoning") is not None and not isinstance(d.get("reasoning"), str):
            raise SystemExit(f"inkling_grade: malformed reply {fp}: reasoning must be a string or null")
        if not d.get("error") and not isinstance(d.get("content"), str):
            raise SystemExit(f"inkling_grade: malformed reply {fp}: content must be a string")
        prompt = run.prompt_for(pid)
        g, code = grade_content(pid, d.get("content") or "") if not d.get("error") else ({"outcome": "harness_error", "detail": d["error"]}, "")
        cut = d.get("finish_reason") == "length"
        rows.append(run.scrub_data({"ts": d["ts"], "phase": "caprerun", "config": config, "cli": "llama.cpp-cuda", "cli_version": "b12600", "model": "Inkling-2-Mini-IQ4_NL.gguf",
                     "effort": "default", "problem": pid, "repeat": 1, "lanes": 1, "wall_s": d["wall_s"], "in_tok": d.get("in_tok"), "out_tok": d.get("out_tok"),
                     "reasoning_chars": len(d.get("reasoning") or ""), "cost_usd": 0.0, "cost_kind": "colab-units", "is_error": bool(d.get("error")), "error": d.get("error"),
                     "prompt_sha": hashlib.sha256(prompt.encode()).hexdigest()[:12], "rung": problems.load(pid).RUNG, "outcome": g["outcome"], "passed": g["outcome"] == "pass",
                     "cut_off": cut, "grade_detail": g.get("detail"), "code_lines": code.count("\n"), "finish_reason": d.get("finish_reason"), "max_tokens": d["max_tokens"],
                     "context": int(ctx), "gen_tok_per_s": d.get("gen_tps"), "over_1200_s": d["wall_s"] > 1200, "host": "Colab L4", "extractor": "bench.grade_all.extract"}))
    rows.sort(key=lambda r: r["ts"])
    path = os.path.join(ROOT, output)
    try:
        existing = run.read_regular(path)
    except FileNotFoundError:
        existing = ""
    except UnicodeDecodeError as exc:
        raise SystemExit(f"inkling_grade: cannot read {os.path.relpath(path, ROOT)}: {exc}")
    except OSError:
        existing = ""
    run.write_rows(path, jsonl_lines(existing) + [json.dumps(r) + "\n" for r in rows])
    print(f"{len(rows)} rows -> {os.path.relpath(output, ROOT)}:", {o: sum(r['outcome'] == o for r in rows) for o in sorted({r['outcome'] for r in rows})}, "cut off:", sum(r["cut_off"] for r in rows))


def old():
    n = same = 0
    for results, raw in OLD:
        try:
            lines = jsonl_lines(run.read_regular(os.path.join(ROOT, results)))
        except (OSError, UnicodeDecodeError) as exc:
            raise SystemExit(f"inkling_grade: cannot read {results}: {exc}")
        for no, line in enumerate(lines, 1):
            if not line.strip(): continue
            try:
                r = json.loads(line)
            except ValueError as exc:
                raise SystemExit(f"inkling_grade: cannot re-grade {results}:{no}: malformed row in {results}: {exc}")
            if not isinstance(r, dict):
                raise SystemExit(f"inkling_grade: cannot re-grade {results}:{no}: malformed row in {results}: expected a JSON object")
            missing = [k for k in ("problem", "outcome", "config") if k not in r]
            if missing:
                raise SystemExit(f"inkling_grade: cannot re-grade {results}:{no}: malformed row in {results}: row in {results} misses {', '.join(missing)}")
            if not isinstance(r["problem"], str) or r["problem"] not in problems.IDS or not isinstance(r["outcome"], str):
                raise SystemExit(f"inkling_grade: cannot re-grade {results}:{no}: malformed row in {results}: problem must be a known problem id and outcome must be a string")
            try:
                base = raw or RETRY_RAW.get(r.get("config"))
            except TypeError:
                base = None
            if not base:
                raise SystemExit(f"inkling_grade: cannot re-grade {results}:{no}: malformed row in {results}: no raw directory for config {r.get('config')!r}")
            fp = os.path.join(ROOT, base, r["problem"] + ".raw.txt")
            try:
                content = run.read_regular(fp).split("=== CONTENT ===\n", 1)[1]
            except (OSError, UnicodeDecodeError, IndexError) as exc:
                raise SystemExit(f"inkling_grade: cannot re-grade {results}:{no}: cannot read raw output {fp}: {type(exc).__name__}: {exc}")
            g, _ = grade_content(r["problem"], content); n += 1; same += g["outcome"] == r["outcome"]
            if g["outcome"] != r["outcome"] or (r["outcome"] == "no_code" and r.get("finish_reason") != "length"):
                print("DIFFERS", r["config"], r["problem"], "stored", r["outcome"], "harness extractor", g["outcome"], r.get("finish_reason"))
    print(f"re-graded {n} earlier Inkling rows with the harness extractor: {same} same outcome, {n - same} different")


USAGE = ("usage: python3 -m tools.inkling_grade new REPLIES CONFIG CONTEXT OUTPUT\n"
         "       python3 -m tools.inkling_grade old")


def usage_error(message):
    print(USAGE, file=sys.stderr)
    print(f"inkling_grade: {message}", file=sys.stderr)
    raise SystemExit(2)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    if not argv:
        usage_error("missing command")
    if argv[0] == "old":
        if len(argv) != 1:
            usage_error("old takes no arguments")
        old()
        return 0
    if argv[0] == "new":
        if len(argv) != 5:
            usage_error("new needs REPLIES, CONFIG, CONTEXT and OUTPUT")
        try:
            ctx = int(argv[3])
        except ValueError:
            usage_error(f"invalid CONTEXT {argv[3]!r}: expected a positive integer")
        if ctx <= 0:
            usage_error("CONTEXT must be a positive integer")
        if not argv[2].strip():
            usage_error("CONFIG must not be empty")
        new(argv[1], argv[2], ctx, argv[4])
        return 0
    usage_error(f"unknown command {argv[0]!r}")


if __name__ == "__main__":
    raise SystemExit(main())
