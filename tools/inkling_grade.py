"""Grade Inkling replies on the host with the harness extractor and the frozen grader (PLAN.md deviation 38).

  python3 -m tools.inkling_grade new REPLIES CONFIG CONTEXT OUTPUT   # replies saved by results/inkling/colab_gen.py
  python3 -m tools.inkling_grade old                                 # re-grade the saved raw text of the earlier rows; writes nothing

The earlier runner took only a fenced block and called anything else no_code; the harness grades the whole text when there is no fence."""
import glob, hashlib, json, os, sys

from bench import grade, grade_all, problems, run

ROOT = run.ROOT
OLD = [("results/2026-11-22-inkling-function.jsonl", "results/inkling/raw-primary"),
       ("results/2026-11-25-inkling-colab-l4-function.jsonl", "results/inkling/colab-l4"),
       ("results/2026-11-22-inkling-retry-function.jsonl", None)]
RETRY_RAW = {"inkling2mini-medium16k": "results/inkling/raw-medium", "inkling2mini-low16k": "results/inkling/raw-low", "inkling2mini-default24k": "results/inkling/raw-def24"}


def grade_content(pid, content):
    code = grade_all.extract(content)
    return (grade.grade_text(pid, code) if code.strip() else {"outcome": "no_code", "detail": "empty completion"}), code


def new(folder, config, ctx, output):
    if not os.path.isdir(folder):
        raise SystemExit(f"inkling_grade: replies directory not found: {folder}")
    try:
        context = int(ctx)
    except ValueError:
        raise SystemExit(f"inkling_grade: CONTEXT must be an integer, got {ctx!r}")
    rows = []
    for fp in sorted(glob.glob(os.path.join(folder, "p*.json"))):
        try:
            d = json.load(open(fp))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"inkling_grade: cannot read reply {fp}: {exc}")
        if not isinstance(d, dict):
            raise SystemExit(f"inkling_grade: reply {fp} is not a JSON object")
        missing = [k for k in ("id", "ts", "wall_s", "max_tokens") if k not in d]
        if missing:
            raise SystemExit(f"inkling_grade: reply {fp} misses {', '.join(missing)}")
        wall = d["wall_s"]
        if isinstance(wall, bool) or not isinstance(wall, (int, float)):
            raise SystemExit(f"inkling_grade: reply {fp} has a non-numeric wall_s")
        pid = d["id"]; prompt = run.prompt_for(pid)
        g, code = grade_content(pid, d.get("content")) if not d.get("error") else ({"outcome": "harness_error", "detail": d.get("error")}, "")
        cut = d.get("finish_reason") == "length"
        rows.append(run.scrub_data({"ts": d["ts"], "phase": "caprerun", "config": config, "cli": "llama.cpp-cuda", "cli_version": "b12600", "model": "Inkling-2-Mini-IQ4_NL.gguf",
                     "effort": "default", "problem": pid, "repeat": 1, "lanes": 1, "wall_s": d["wall_s"], "in_tok": d.get("in_tok"), "out_tok": d.get("out_tok"),
                     "reasoning_chars": len(d.get("reasoning") or ""), "cost_usd": 0.0, "cost_kind": "colab-units", "is_error": bool(d.get("error")), "error": d.get("error"),
                     "prompt_sha": hashlib.sha256(prompt.encode()).hexdigest()[:12], "rung": problems.load(pid).RUNG, "outcome": g["outcome"], "passed": g["outcome"] == "pass",
                     "cut_off": cut, "grade_detail": g.get("detail"), "code_lines": code.count("\n"), "finish_reason": d.get("finish_reason"), "max_tokens": d["max_tokens"],
                     "context": int(ctx), "gen_tok_per_s": d.get("gen_tps"), "over_1200_s": d["wall_s"] > 1200, "host": "Colab L4", "extractor": "bench.grade_all.extract"}))
    rows.sort(key=lambda r: r["ts"])
    run.write_rows(os.path.join(ROOT, output), [json.dumps(r) + "\n" for r in rows])
    print(f"{len(rows)} rows -> {output}:", {o: sum(r['outcome'] == o for r in rows) for o in sorted({r['outcome'] for r in rows})}, "cut off:", sum(r["cut_off"] for r in rows))


def old():
    n = same = 0
    for results, raw in OLD:
        try:
            src = open(os.path.join(ROOT, results))
        except OSError as exc:
            raise SystemExit(f"inkling_grade: cannot read {results}: {exc}")
        with src:
            for line in src:
                if not line.strip(): continue
                try:
                    r = json.loads(line)
                except ValueError as exc:
                    raise SystemExit(f"inkling_grade: malformed row in {results}: {exc}")
                if not isinstance(r, dict):
                    raise SystemExit(f"inkling_grade: malformed row in {results}")
                missing = [k for k in ("problem", "outcome", "config") if k not in r]
                if missing:
                    raise SystemExit(f"inkling_grade: row in {results} misses {', '.join(missing)}")
                if not isinstance(r["problem"], str) or not isinstance(r["outcome"], str):
                    raise SystemExit(f"inkling_grade: row in {results} has non-string problem or outcome")
                base = raw or RETRY_RAW.get(r.get("config"))
                if not base:
                    raise SystemExit(f"inkling_grade: no raw directory for config {r.get('config')!r}")
                fp = os.path.join(ROOT, base, str(r.get("problem")) + ".raw.txt")
                try:
                    content = open(fp).read().split("=== CONTENT ===\n", 1)[1]
                except (OSError, IndexError) as exc:
                    raise SystemExit(f"inkling_grade: cannot read raw output {fp}: {exc}")
                g, _ = grade_content(r["problem"], content); n += 1; same += g["outcome"] == r["outcome"]
                if g["outcome"] != r["outcome"] or (r["outcome"] == "no_code" and r.get("finish_reason") != "length"):
                    print("DIFFERS", r["config"], r["problem"], "stored", r["outcome"], "harness extractor", g["outcome"], r.get("finish_reason"))
    print(f"re-graded {n} earlier Inkling rows with the harness extractor: {same} same outcome, {n - same} different")


USAGE = ("usage: python3 -m tools.inkling_grade new REPLIES CONFIG CONTEXT OUTPUT\n"
         "       python3 -m tools.inkling_grade old")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(USAGE, file=sys.stderr); return 2
    if argv[0] in ("-h", "--help"):
        print(USAGE); return 0
    if argv[0] == "old":
        if len(argv) != 1:
            print(USAGE, file=sys.stderr); return 2
        old(); return 0
    if argv[0] != "new" or len(argv) != 5:
        print(USAGE, file=sys.stderr); return 2
    new(*argv[1:5])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
