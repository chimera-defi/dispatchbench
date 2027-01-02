"""Offline receipts and paired analysis for the issue 28020 effort trial."""
import argparse
import json
import math
import random
import statistics
from pathlib import Path

from analysis.stats import p90, paired_boot
from analysis.terra_priority import wilson
from bench.effort_pairs import ARMS, OUTPUT, PROVIDERS, validate_manifest
from bench.fsutil import jsonl_lines, read_regular

N_BOOT = 10_000


def finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def whole_number(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0 and finite_number(value)


def validate_row(row, manifest):
    jobs = {job["job_id"]: job for job in manifest["jobs"]}
    job_id = row.get("job_id") if isinstance(row, dict) else None
    if not isinstance(job_id, str) or job_id not in jobs:
        raise ValueError(f"unknown or malformed job receipt: {row.get('job_id') if isinstance(row, dict) else row!r}")
    job = jobs[row["job_id"]]
    label = job["job_id"]
    for field in ("provider_name", "fixture_id", "arm", "cache_key"):
        if row.get(field) != (manifest["provider_name"] if field == "provider_name" else job[field]):
            raise ValueError(f"{label}: {field} does not match the manifest")
    if row.get("request_args") != job["request_args"]:
        raise ValueError(f"{label}: sent arguments differ from the manifest")
    effective = row.get("effective")
    if not isinstance(effective, dict):
        raise ValueError(f"{label}: effective settings are required")
    requested = manifest["requested"]
    expected = {"model": requested["provider_model"], "revision": requested["revision"], "speed": requested["speed"], "thinking": row["arm"]}
    for field, value in expected.items():
        if effective.get(field) != value:
            raise ValueError(f"{label}: ignored or mismatched {field}: expected {value!r}, got {effective.get(field)!r}")
    ids = row.get("ids")
    if not isinstance(ids, dict) or any(not isinstance(ids.get(k), str) or not ids[k] for k in manifest["harness"]["id_fields_required"]):
        raise ValueError(f"{label}: request, session, checkout, and grade IDs are required")
    checkout = row.get("checkout")
    if not isinstance(checkout, dict) or checkout.get("isolated") is not True or checkout.get("source_checkout_mutated") is not False:
        raise ValueError(f"{label}: an isolated checkout with no source mutation is required")
    if checkout.get("fixture_sha256") != job["checkout"]["fixture_sha256"] or checkout.get("cleaned_up") is not True:
        raise ValueError(f"{label}: checkout archive or cleanup receipt is invalid")
    tests = row.get("tests")
    if not isinstance(tests, dict) or tests.get("grader") != job["tests"]["grader"]:
        raise ValueError(f"{label}: DispatchBench grader receipt is required")
    if tests.get("test_sha256") != job["tests"]["test_sha256"] or tests.get("timeout_s") != job["tests"]["timeout_s"]:
        raise ValueError(f"{label}: tests or timeout differ from the pair")
    if not isinstance(tests.get("ran"), bool) or not whole_number(tests.get("passed")) or not whole_number(tests.get("total")):
        raise ValueError(f"{label}: invalid test counts")
    if tests["passed"] > tests["total"] or (tests["ran"] and tests["total"] == 0) or (not tests["ran"] and (tests["passed"] or tests["total"])):
        raise ValueError(f"{label}: invalid test execution receipt")
    if row.get("status") not in ("completed", "error") or not isinstance(row.get("failures"), list):
        raise ValueError(f"{label}: invalid status or failure history")
    if not whole_number(row.get("retry_count")) or row["retry_count"] > manifest["cache"]["infrastructure_retry_limit"]:
        raise ValueError(f"{label}: retry count exceeds the fixed policy")
    if not finite_number(row.get("wall_s")) or row["wall_s"] <= 0:
        raise ValueError(f"{label}: wall_s must be positive and finite")
    usage = row.get("usage")
    if not isinstance(usage, dict) or any(not whole_number(usage.get(k)) for k in ("input_tokens", "output_tokens")):
        raise ValueError(f"{label}: token usage is required")
    if row.get("cost_usd") is not None and (not finite_number(row["cost_usd"]) or row["cost_usd"] < 0):
        raise ValueError(f"{label}: invalid cost")
    quota = row.get("quota")
    if quota is not None and (not isinstance(quota, dict) or quota.get("plan") != "existing"):
        raise ValueError(f"{label}: only existing-plan quota receipts are accepted")
    return True


def solved(row):
    tests = row["tests"]
    return row["status"] == "completed" and tests["ran"] and tests["total"] > 0 and tests["passed"] == tests["total"]


def tested(row):
    return row["tests"]["ran"] and row["tests"]["total"] > 0


def paired_median_interval(differences, seed=28020):
    if not differences:
        return None
    rng = random.Random(seed)
    values = []
    for _ in range(N_BOOT):
        sample = [differences[rng.randrange(len(differences))] for _ in differences]
        values.append(statistics.median(sample))
    values.sort()
    return [statistics.median(differences), values[int(0.025 * N_BOOT)], values[int(0.975 * N_BOOT) - 1]]


def arm_summary(rows):
    walls = [row["wall_s"] for row in rows]
    output = sum(row["usage"]["output_tokens"] for row in rows)
    complete_cost = bool(rows) and all(row.get("cost_usd") is not None for row in rows)
    return {
        "rows": len(rows),
        "solved": sum(solved(row) for row in rows),
        "tested": sum(tested(row) for row in rows),
        "solved_wilson95": list(wilson(sum(solved(row) for row in rows), len(rows))) if rows else None,
        "failures": sum(len(row["failures"]) for row in rows),
        "failed_jobs": sum(row["status"] == "error" for row in rows),
        "retries": sum(row["retry_count"] for row in rows),
        "wall_s_total": sum(walls) if walls else None,
        "wall_s_median": statistics.median(walls) if walls else None,
        "wall_s_p90": p90(walls) if walls else None,
        "input_tokens": sum(row["usage"]["input_tokens"] for row in rows) if rows else None,
        "output_tokens": output if rows else None,
        "output_tokens_per_s": output / sum(walls) if walls else None,
        "cost_usd_total": sum(row["cost_usd"] for row in rows) if complete_cost else None,
        "cost_complete": complete_cost,
        "quota": [row["quota"] for row in rows if row.get("quota") is not None]
    }


def _effective_text(row):
    try:
        return json.dumps(row["effective"], sort_keys=True)
    except RecursionError:
        raise ValueError(f"{row['job_id']}: effective settings are nested too deeply") from None


def analyze(manifest, rows):
    validate_manifest(manifest)
    seen = set()
    for row in rows:
        validate_row(row, manifest)
        if row["job_id"] in seen:
            raise ValueError(f"duplicate receipt: {row['job_id']}")
        seen.add(row["job_id"])
    by_arm = {arm: sorted((row for row in rows if row["arm"] == arm), key=lambda row: row["job_id"]) for arm in ARMS}
    jobs = {job["job_id"]: job for job in manifest["jobs"]}
    pairs = []
    for fixture_id in sorted({job["fixture_id"] for job in manifest["jobs"]}):
        pair = {}
        for arm in ARMS:
            job = next((job for job in manifest["jobs"] if job["fixture_id"] == fixture_id and job["arm"] == arm), None)
            pair[arm] = next((row for row in rows if job is not None and row["job_id"] == job["job_id"]), None)
        if all(pair.values()):
            pairs.append(pair)
    low_cells = {pair["low"]["fixture_id"]: [int(solved(pair["low"]))] for pair in pairs}
    default_cells = {pair["default"]["fixture_id"]: [int(solved(pair["default"]))] for pair in pairs}
    if pairs:
        point, lo, hi, n = paired_boot(low_cells, default_cells, n_boot=N_BOOT, seed=28020)
        solved_interval = [point, lo, hi]
        wall_differences = [pair["low"]["wall_s"] - pair["default"]["wall_s"] for pair in pairs]
        wall_interval = paired_median_interval(wall_differences)
    else:
        n = 0
        solved_interval = None
        wall_interval = None
    changes = {
        "both_solved": sum(solved(pair["low"]) and solved(pair["default"]) for pair in pairs),
        "low_only": sum(solved(pair["low"]) and not solved(pair["default"]) for pair in pairs),
        "default_only": sum(solved(pair["default"]) and not solved(pair["low"]) for pair in pairs),
        "neither_solved": sum(not solved(pair["low"]) and not solved(pair["default"]) for pair in pairs)
    }
    costs = [row.get("cost_usd") for row in rows]
    return {
        "provider_name": manifest["provider_name"],
        "status": "complete" if len(rows) == len(jobs) else "partial" if rows else "not_run",
        "requested": manifest["requested"],
        "effective": {arm: sorted({_effective_text(row) for row in by_arm[arm]}) for arm in ARMS},
        "arms": {arm: arm_summary(by_arm[arm]) for arm in ARMS},
        "paired": {
            "complete_pairs": n,
            "missing_jobs": [job_id for job_id in jobs if job_id not in seen],
            "changes": changes,
            "solved_low_minus_default": solved_interval,
            "median_wall_low_minus_default_s": wall_interval,
            "bootstrap": {"resamples": N_BOOT, "seed": 28020, "unit": "archived brief"}
        },
        "cost_usd_total": sum(costs) if rows and all(cost is not None for cost in costs) else None,
        "interpretation": "Ten paired briefs are a small pilot; absence of a detected difference is not evidence of equal quality."
    }


def number(value, digits=2):
    return "not measured" if value is None else f"{value:.{digits}f}"


def interval(value, scale=1):
    if value is None:
        return "not measured"
    return f"{value[0] * scale:+.3f} [{value[1] * scale:+.3f}, {value[2] * scale:+.3f}]"


def render(results):
    lines = [
        "# DeepSeek Flash low-thinking versus default",
        "",
        "Offline analysis only. A ten-pair pilot cannot establish equal quality; missing dollar costs remain unmeasured rather than zero.",
        ""
    ]
    for result in results:
        lines += [f"## {result['provider_name']}", "", f"Status: **{result['status']}**.", ""]
        if result["status"] == "not_run":
            lines += ["No trial receipts exist; solved, tested, timing, throughput, cost, and quota are not measured.", ""]
            continue
        lines += [
            "| arm | rows | solved | tested | failures | retries | median s | p90 s | total s | output tokens/s | total cost USD | quota readings |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"
        ]
        for arm in ARMS:
            summary = result["arms"][arm]
            lines.append(
                f"| {arm} | {summary['rows']} | {summary['solved']} | {summary['tested']} | {summary['failures']} | {summary['retries']} | "
                f"{number(summary['wall_s_median'])} | {number(summary['wall_s_p90'])} | {number(summary['wall_s_total'])} | {number(summary['output_tokens_per_s'])} | "
                f"{number(summary['cost_usd_total'])} | {len(summary['quota'])} |"
            )
        paired = result["paired"]
        changes = paired["changes"]
        lines += [
            "",
            f"Complete pairs: {paired['complete_pairs']}; both solved {changes['both_solved']}, low only {changes['low_only']}, default only {changes['default_only']}, neither {changes['neither_solved']}.",
            "",
            f"Low minus default solved rate (95% paired bootstrap): {interval(paired['solved_low_minus_default'])}.",
            "",
            f"Low minus default median wall seconds (95% paired bootstrap): {interval(paired['median_wall_low_minus_default_s'])}.",
            "",
            f"Missing jobs: {', '.join(paired['missing_jobs']) if paired['missing_jobs'] else 'none'}.",
            ""
        ]
    return "\n".join(lines)


def read_rows(path):
    rows = []
    for line in jsonl_lines(read_regular(path)):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"malformed row in {path}: {exc}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"malformed row in {path}: expected a JSON object")
        rows.append(row)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", action="append", type=Path)
    parser.add_argument("--rows", action="append", default=[], help="PROVIDER=JSONL")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    manifests = args.manifest or [OUTPUT / f"{name}.manifest.json" for name in PROVIDERS]
    supplied = {}
    for item in args.rows:
        provider, separator, path = item.partition("=")
        if not separator or provider not in PROVIDERS:
            parser.error("--rows must be PROVIDER=JSONL")
        try:
            supplied[provider] = read_rows(path)
        except (OSError, ValueError, RecursionError) as exc:
            raise SystemExit(f"effort_pairs: cannot read rows {path}: {exc}") from None
    results = []
    for path in manifests:
        try:
            manifest = json.loads(read_regular(path))
        except (OSError, ValueError, RecursionError) as exc:
            raise SystemExit(f"effort_pairs: cannot read manifest {path}: {exc}") from None
        try:
            provider_name = manifest["provider_name"] if isinstance(manifest, dict) else None
            results.append(analyze(manifest, supplied.get(provider_name, [])))
        except RecursionError:
            raise SystemExit("effort_pairs: manifest or receipt is nested too deeply") from None
        except ValueError as exc:
            raise SystemExit(f"effort_pairs: {exc}") from None
    print(json.dumps(results, indent=2) if args.json else render(results))


if __name__ == "__main__":
    main()
