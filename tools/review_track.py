"""Review track (PLAN.md deviation 38): can a model tell a failing answer from a passing one, and prove it?

  python3 -m tools.review_track pick                  # seeded choice of 6 failing + 6 passing answers -> reruns/2026-12-03/
  python3 -m tools.review_track grade NAME REPLIES    # REPLIES: a folder of <id>.json files holding {"content": ...}
  python3 -m tools.review_track ask-bedrock MODEL_ID REPLIES STOP_AT_USD   # one call per prompt, replies saved to REPLIES

A "wrong" verdict is a catch only when the reviewed code's output on the input the reviewer gives differs from ref().
"""
import ast
import glob
import inspect
import json
import math
import os
import random
import re
import sys

from bench import grade, problems, run
from bench.run import scrub_data
from bench.grade_all import fences

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOL = os.path.join(ROOT, "results", "solutions")
OUT = os.path.join(ROOT, "reruns", "2026-12-03")  # outside results/: every results/**/*.jsonl is hashed into the dataset
SET, KEY = os.path.join(OUT, "review-set.json"), os.path.join(OUT, "review-key.json")
SEED, N_PROBLEMS = 1203, 6
PROMPT = """Review this answer to a programming task.

## Task
{statement}

Signature: `{signature}`

## Answer under review
```python
{code}
```

Is it correct? If not, give one input where it fails and the right answer.

End your reply with one fenced json block and nothing after it. Either
{{"verdict": "correct"}}
or
{{"verdict": "wrong", "call": "<one Python call of the function with literal arguments, within the task's constraints>", "expected": "<the right return value, as a Python literal>"}}"""


def _simple_id(value):
    return isinstance(value, str) and bool(value) and value not in (".", "..") and not any(ch in value for ch in ("/", "\\", "\0"))


def _answer_path(rel, base=None):
    if not isinstance(rel, str) or not rel or "\0" in rel:
        return None
    base = os.path.realpath(base or ROOT)
    path = os.path.realpath(os.path.join(ROOT, rel))
    try:
        return path if os.path.commonpath([path, base]) == base else None
    except ValueError:
        return None


def _finite_nonnegative(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def _write_pair(files):
    """Stage every file before replacing any, and put back the files already replaced if a later one fails."""
    staged = []; replaced = []
    try:
        for path, data in files:
            tmp = f"{path}.{os.getpid()}.staged"
            run.write_file_atomic(tmp, data)
            staged.append((tmp, path))
        for tmp, path in staged:
            old = run.read_regular(path, binary=True) if os.path.lexists(path) else None
            os.replace(tmp, path)
            replaced.append((path, old))
    except BaseException:
        for path, old in replaced:
            if old is None: os.unlink(path)
            else: run.write_file_atomic(path, old)
        raise
    finally:
        for tmp, _ in staged:
            try: os.unlink(tmp)
            except OSError: pass


def answers(pid):
    """(outcome, grade detail, path) for every listed answer whose author is not a reviewer in this track."""
    try:
        text = run.read_regular(os.path.join(SOL, pid, "index.md"))
    except OSError as exc:
        raise SystemExit(f"review_track: cannot read answer index for {pid}: {exc}")
    for line in text.splitlines():
        c = [x.strip() for x in line.split("|")]
        m = re.search(r"\]\(([^)]+\.py)\)", line)
        if len(c) > 6 and m and not c[1].startswith("haiku") and "+" not in c[1]:
            yield c[4], c[5], os.path.join("results", "solutions", pid, m.group(1))


def pick():
    rng = random.Random(SEED); pool = {}
    for pid in sorted(p for p in problems.IDS if os.path.exists(os.path.join(SOL, p, "index.md"))):
        rows = sorted(answers(pid), key=lambda r: r[2])
        bad = [r for r in rows if r[0] in ("wrong", "crash") and r[1].startswith("small case")]  # a small failing input exists
        good = [r for r in rows if r[0] == "pass"]
        if bad and good: pool[pid] = (bad, good)
    if len(pool) < N_PROBLEMS:
        raise SystemExit(f"review_track: need {N_PROBLEMS} problems with both passing and failing answers, found {len(pool)}")
    items = []
    for pid in sorted(rng.sample(sorted(pool), N_PROBLEMS)):
        for r in (rng.choice(pool[pid][0]), rng.choice(pool[pid][1])):
            items.append({"problem": pid, "outcome": r[0], "grade_detail": r[1], "file": r[2]})
    rng.shuffle(items)
    run._refuse_symlinked_dirs(OUT)
    os.makedirs(OUT, exist_ok=True); prompts, key = [], {}
    for i, it in enumerate(items, 1):
        m = problems.load(it["problem"]); rid = f"rv{i:02d}"
        path = _answer_path(it["file"], SOL)
        if path is None:
            raise SystemExit(f"review_track: answer file is outside results/solutions: {it['file']!r}")
        try:
            code = run.read_regular(path).strip()
        except OSError as exc:
            raise SystemExit(f"review_track: cannot read answer {it['file']}: {exc}")
        prompts.append({"id": rid, "prompt": PROMPT.format(statement=m.STATEMENT.strip(), signature=m.SIGNATURE, code=code)})
        key[rid] = it
    _write_pair([(SET, json.dumps(prompts, indent=1)), (KEY, json.dumps(key, indent=1))])
    print(f"picked {len(items)} answers on {sorted({k['problem'] for k in key.values()})}; pool was {len(pool)} problems")


def verdict(text):
    if not isinstance(text, str):
        return None
    blocks = [body for info, body in fences(text) if not info.strip() or re.match(r"json\b", info.strip(), re.I)]
    for b in reversed(blocks):
        try:
            d = json.loads(b)
            if isinstance(d, dict) and d.get("verdict") in ("correct", "wrong"): return d
        except ValueError: pass
    return None


_MAX_CONST_LEN = 1_000_000


def _const(node):
    """Evaluate a constant expression: literals joined by +, - and *.

    Reviewers write "-" * 2000 rather than 2000 minus signs (both historical review passes did, and
    grading reported their calls unreadable), so ast.literal_eval alone loses real catches. Names,
    calls and other nodes are refused, and repetition is size-capped before it runs, so compact
    text like "x" * 10000000 cannot allocate an unbounded value."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (str, bytes, int, float, complex, bool, type(None))):
            return node.value
        raise TypeError("not a literal constant")
    if isinstance(node, ast.List):
        return [_const(e) for e in node.elts]
    if isinstance(node, ast.Tuple):
        return tuple(_const(e) for e in node.elts)
    if isinstance(node, ast.Set):
        return {_const(e) for e in node.elts}
    if isinstance(node, ast.Dict):
        if any(k is None for k in node.keys):
            raise TypeError("dict unpacking is not a literal")
        return {_const(k): _const(v) for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub, ast.Invert, ast.Not)):
        value = _const(node.operand)
        if isinstance(node.op, ast.UAdd): return +value
        if isinstance(node.op, ast.USub): return -value
        if isinstance(node.op, ast.Invert): return ~value
        return not value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)):
        left, right = _const(node.left), _const(node.right)
        if isinstance(node.op, ast.Mult):
            seq, count = (left, right) if isinstance(left, (str, bytes, list, tuple)) else \
                (right, left) if isinstance(right, (str, bytes, list, tuple)) else (None, None)
            if isinstance(count, int) and count > 0 and len(seq) * count > _MAX_CONST_LEN:
                raise ValueError("repeated value is too large")
            if isinstance(left, int) and isinstance(right, int) and left.bit_length() + right.bit_length() > _MAX_CONST_LEN:
                raise ValueError("number is too large")
        if isinstance(node.op, ast.Add) and isinstance(left, (str, bytes, list, tuple)) and \
                isinstance(right, (str, bytes, list, tuple)) and len(left) + len(right) > _MAX_CONST_LEN:
            raise ValueError("joined value is too large")
        if isinstance(node.op, ast.Add): return left + right
        if isinstance(node.op, ast.Sub): return left - right
        return left * right
    raise TypeError(f"not a constant expression: {type(node).__name__}")


def check(it, v):
    """Does the reviewed code really fail on the reviewer's input? Returns (failed, detail, the reviewer's expected value was right)."""
    rel = it.get("file")
    if not isinstance(rel, str) or not rel:
        return False, "review item has no answer file", None
    path = _answer_path(rel)
    if path is None:
        return False, "answer file is outside the repository", None
    try:
        m = problems.load(it["problem"])
    except (KeyError, ModuleNotFoundError, TypeError):
        return False, f"unknown problem: {it.get('problem')!r}", None
    try:
        call = ast.parse(str(v.get("call", "")).strip(), mode="eval").body
        assert isinstance(call, ast.Call)
        args = []
        for a in call.args:
            if isinstance(a, ast.Starred):
                starred = _const(a.value)
                if not isinstance(starred, (list, tuple)):
                    raise TypeError("starred argument is not a literal sequence")
                args.extend(starred)
            else:
                args.append(_const(a))
        if call.keywords:
            if any(k.arg is None for k in call.keywords):
                raise TypeError("star keywords")
            kw = {k.arg: _const(k.value) for k in call.keywords}
            bound = inspect.signature(m.ref).bind(*args, **kw)
            if bound.kwargs:
                raise TypeError("keyword-only arguments cannot run positionally")
            args = list(bound.args)
    except Exception as e:
        return False, f"call not readable: {type(e).__name__}", None
    try: want = grade._norm(m.ref(*grade._norm(args)))
    except Exception as e: return False, f"ref() rejects the input: {type(e).__name__}", None
    try: said = "expected" in v and grade._same(grade._norm(ast.literal_eval(str(v["expected"]))), want)
    except Exception: said = False
    res, st = grade.run_sandbox(path, m.FUNC, [grade._norm(args)], 20)
    if st != "ok": return True, st[:80], said
    r = res[0]
    if "err" in r: return True, "raises " + r["err"][:60], said
    differs = not grade._same(r["out"], want)
    return differs, "output differs" if differs else "same output as ref()", said


def grade_replies(name, folder):
    if not _simple_id(name):
        raise SystemExit(f"review_track: invalid reviewer name {name!r}")
    if not isinstance(folder, str) or not folder.strip():
        raise SystemExit("review_track: REPLIES folder must not be empty")
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise SystemExit(f"review_track: REPLIES is not a directory: {folder}")
    try:
        key = json.loads(run.read_regular(KEY))
        if not isinstance(key, dict):
            raise ValueError("review key is not a JSON object")
        if not all(isinstance(it, dict) and isinstance(it.get("problem"), str) and isinstance(it.get("outcome"), str) for it in key.values()):
            raise ValueError("review key entries must be objects with string problem and outcome")
        if not all(_simple_id(rid) for rid in key):
            raise ValueError("review key ids must be simple non-empty names")
    except (OSError, ValueError) as exc:
        raise SystemExit(f"review_track: cannot read {KEY}: {exc}")
    rows = []
    for rid, it in sorted(key.items()):
        fp = os.path.join(folder, rid + ".json")
        present = os.path.exists(fp)
        d = {}; malformed = None
        if present:
            try:
                raw = json.loads(run.read_regular(fp))
                if isinstance(raw, dict):
                    d = raw
                else:
                    malformed = "reply is not a JSON object"
            except (OSError, ValueError) as exc:
                malformed = str(exc)
        if present and not malformed and not isinstance(d.get("content"), str):
            malformed = "reply content is not a string"
        if malformed:
            rows.append(scrub_data({"reviewer": name, "id": rid, "problem": it.get("problem"), "truth": "fails" if it.get("outcome") != "pass" else "passes",
                         "truth_detail": it.get("grade_detail"), "finish_reason": None, "out_tok": None, "wall_s": None, "verdict": None,
                         "result": "malformed reply", "detail": scrub_data(malformed)[:200]}))
            continue
        v = verdict(d.get("content")); bad = it["outcome"] != "pass"
        row = {"reviewer": name, "id": rid, "problem": it["problem"], "truth": "fails" if bad else "passes", "truth_detail": it.get("grade_detail"),
               "finish_reason": d.get("finish_reason"), "out_tok": d.get("out_tok"), "wall_s": d.get("wall_s"), "verdict": (v or {}).get("verdict")}
        if not present: row["result"] = "not run"
        elif v is None: row["result"] = "cut off" if d.get("finish_reason") == "length" else "no verdict"
        elif v["verdict"] == "correct": row["result"] = "missed" if bad else "correct accept"
        else:
            failed, detail, said = check(it, v)
            row.update(call=scrub_data(str(v.get("call")))[:300], expected=scrub_data(str(v.get("expected")))[:200], check=detail, expected_right=said)
            row["result"] = ("catch" if failed else "flagged, input does not fail") if bad else ("false alarm" if not failed else "false alarm, but the input does fail")
        rows.append(scrub_data(row))
    out = os.path.join(OUT, f"review-{name}.jsonl")
    run._refuse_symlinked_dirs(OUT)
    os.makedirs(OUT, exist_ok=True)
    run.write_file_atomic(out, "".join(json.dumps(r) + "\n" for r in rows))
    tally = {}
    for r in rows: tally[r["result"]] = tally.get(r["result"], 0) + 1
    print(name, tally, "->", os.path.relpath(out, ROOT))


def ask_bedrock(mid, folder, stop_at):
    """Send each review prompt once to a Bedrock model (same call as the function bench: no effort, no sampling, the model's output maximum).
    Replies are saved beside the set, not in cache/calls, so this spend is NOT in run.bedrock_spend(): no new call starts once it reaches stop_at."""
    if mid not in run.BEDROCK_PRICE:
        raise SystemExit(f"review_track: unknown Bedrock model {mid!r}")
    if not isinstance(folder, str) or not folder.strip():
        raise SystemExit("review_track: REPLIES folder must not be empty")
    if not _finite_nonnegative(stop_at):
        raise SystemExit("review_track: STOP_AT_USD must be a finite non-negative number")
    try:
        prompts = json.loads(run.read_regular(SET))
        if not isinstance(prompts, list) or not all(isinstance(p, dict) and _simple_id(p.get("id")) and isinstance(p.get("prompt"), str) for p in prompts):
            raise ValueError("review set is not a list of {id, prompt} objects with simple ids")
        if len({p["id"] for p in prompts}) != len(prompts):
            raise ValueError("review set prompt ids must be unique")
    except (OSError, ValueError) as exc:
        raise SystemExit(f"review_track: cannot read {SET}: {exc}")
    try:
        run._refuse_symlinked_dirs(folder)
        os.makedirs(folder, exist_ok=True)
    except OSError as exc:
        raise SystemExit(f"review_track: cannot create replies folder {folder}: {exc}")

    def cost_file(path):
        try:
            d = json.loads(run.read_regular(path))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"review_track: cannot read reply {path}: {exc}")
        if not isinstance(d, dict):
            raise SystemExit(f"review_track: cannot read reply {path}: expected a JSON object")
        if d.get("cost_usd") is not None:
            value = d["cost_usd"]
            if not _finite_nonnegative(value):
                raise SystemExit(f"review_track: invalid cost_usd in reply {path}")
            return value
        status = d.get("http_status")
        if isinstance(status, int) and not isinstance(status, bool) and 400 <= status < 600:
            return 0.0  # an error reply that came back with a status is not billed (bench.run.bedrock_spend counts it 0)
        mt = d.get("max_tokens")  # no usage = worst case
        cap = run.BEDROCK_MAX_TOKENS if mt is None or mt == 0 else mt
        if not _finite_nonnegative(cap):
            raise SystemExit(f"review_track: reply {path} has neither cost_usd nor max_tokens")
        worst = run.BEDROCK_PRICE[mid][1] * cap / 1e6 + 0.01  # match bench.run.bedrock_spend worst case
        if not math.isfinite(worst):
            raise SystemExit(f"review_track: max_tokens overflows spend in reply {path}")
        return worst

    def spent_usd():
        # Every saved reply counts, also one whose prompt has since left the set.
        return sum(cost_file(f) for f in sorted(glob.glob(os.path.join(glob.escape(folder), "*.json"), include_hidden=True)))

    for p in prompts:
        fp = os.path.join(folder, p["id"] + ".json")
        spent = spent_usd()
        if os.path.exists(fp): continue
        if spent >= stop_at: print(f"stopped before {p['id']}: ${spent:.4f} >= ${stop_at}"); break
        res, _ = run.call_bedrock(mid, "default", p["prompt"], ROOT)
        d = {"id": p["id"], "model": mid, "content": res["text"], **{k: res.get(k) for k in ("finish_reason", "in_tok", "out_tok", "reasoning_tok", "wall_s", "cost_usd", "max_tokens", "error", "http_status")}}
        run.write_file_atomic(fp, json.dumps(d, indent=1))
        print(p["id"], d["finish_reason"], d["out_tok"], round(d["wall_s"], 1), d["cost_usd"], d["error"] or "", flush=True)
    print(f"spent ${spent_usd():.4f}")


USAGE = "usage: python3 -m tools.review_track pick | grade NAME REPLIES | ask-bedrock MODEL_ID REPLIES STOP_AT_USD"


def usage_error(message):
    print(USAGE, file=sys.stderr)
    print(f"review_track: {message}", file=sys.stderr)
    raise SystemExit(2)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        usage_error("missing command")
    if argv[0] == "pick":
        if len(argv) != 1: usage_error("pick takes no arguments")
        pick()
    elif argv[0] == "grade":
        if len(argv) != 3: usage_error("grade needs NAME and REPLIES")
        grade_replies(argv[1], argv[2])
    elif argv[0] == "ask-bedrock":
        if len(argv) != 4: usage_error("ask-bedrock needs MODEL_ID, REPLIES and STOP_AT_USD")
        try:
            stop_at = float(argv[3])
        except ValueError:
            usage_error(f"invalid STOP_AT_USD {argv[3]!r}")
        if not _finite_nonnegative(stop_at):
            usage_error("STOP_AT_USD must be a finite non-negative number")
        ask_bedrock(argv[1], argv[2], stop_at)
    else:
        usage_error(f"unknown command {argv[0]!r}")


if __name__ == "__main__":
    main()
