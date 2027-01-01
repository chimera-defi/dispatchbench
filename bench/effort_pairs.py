"""Offline paired DeepSeek Flash trial manifests for issue 28020."""
import argparse
import hashlib
import json
import random
from pathlib import Path

from bench.fsutil import read_regular
from bench.run import cache_state

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "bench" / "effort_pair_fixtures.json"
OUTPUT = ROOT / "docs" / "effort_pairs_28020"
ARMS = ("low", "default")
PROVIDERS = {
    "opencode-go-fast": {
        "provider": "opencode-go",
        "provider_model": "opencode-go/deepseek-v4p1-flash",
        "model": "deepseek-v4p1-flash",
        "revision": "1214",
        "speed": "go-fast",
        "blockers": [
            "swarm-tuner executable not found on PATH",
            "opencode models opencode-go returned: Provider not found: opencode-go",
            "provider acceptance and effective low/default thinking receipts are unverified"
        ]
    },
    "fireworks-nexus-ultra-fast": {
        "provider": "fireworks",
        "provider_model": "fireworks/accounts/fireworks/routers/deepseek-v4p1-flash-1214-ultrafast",
        "model": "accounts/fireworks/routers/deepseek-v4p1-flash-1214-ultrafast",
        "revision": "1214",
        "speed": "ultrafast",
        "blockers": [
            "swarm-tuner executable not found on PATH",
            "provider acceptance and effective low/default thinking receipts are unverified"
        ]
    }
}


def cache_path(root, job):
    return Path(root) / "cache" / "effort_pairs" / f"{job['cache_key']}.json"


def cache_state_for(root, job):
    return cache_state(str(cache_path(root, job)))


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def load_archive(path=FIXTURES):
    archive = json.loads(read_regular(path))
    if not isinstance(archive, dict):
        raise ValueError("invalid fixture archive header")
    fixtures = archive.get("fixtures")
    if (archive.get("schema_version") != 1 or archive.get("sanitized") is not True
            or not isinstance(fixtures, list) or not isinstance(archive.get("archive_id"), str)
            or not archive["archive_id"] or not all(isinstance(fixture, dict) for fixture in fixtures)):
        raise ValueError("invalid fixture archive header")
    ids = [fixture.get("id") for fixture in fixtures]
    if len(fixtures) != 10 or not all(isinstance(fixture_id, str) and fixture_id for fixture_id in ids) or len(set(ids)) != 10:
        raise ValueError("exactly ten unique fixtures are required")
    required = {"id", "category", "brief", "starter", "reference", "test_source", "timeout_s", "test_timeout_s"}
    for fixture in fixtures:
        if set(fixture) != required or not all(isinstance(fixture[k], str) and fixture[k] for k in ("id", "category", "brief")):
            raise ValueError(f"invalid fixture: {fixture.get('id')}")
        if any(not isinstance(fixture[k], list) or not fixture[k] or not all(isinstance(line, str) for line in fixture[k]) for k in ("starter", "reference", "test_source")):
            raise ValueError(f"invalid archived source: {fixture['id']}")
        if fixture["timeout_s"] != 900 or fixture["test_timeout_s"] != 300:
            raise ValueError("trial and test timeouts must remain fixed")
    return archive


def cache_identity(provider_name, provider, fixture, arm):
    request_args = ["--variant", "low"] if arm == "low" else []
    return {
        "schema_version": 1,
        "experiment": "db-effort-pairs-1222",
        "provider": provider_name,
        "provider_model": provider["provider_model"],
        "revision": provider["revision"],
        "speed": provider["speed"],
        "cli": "opencode",
        "cli_version": "1.19.6",
        "arm": arm,
        "request_args": request_args,
        "fixture_sha256": digest(fixture),
        "test_sha256": digest(fixture["test_source"]),
        "timeout_s": fixture["timeout_s"],
        "test_timeout_s": fixture["test_timeout_s"],
        "grader": "bench.agentic.run.hidden_pytest",
        "checkout": "isolated-ephemeral"
    }


def fixed_policy(provider_name, fixture_archive):
    """Everything in a manifest except its jobs: build_manifest writes it, validate_manifest pins it."""
    provider = PROVIDERS[provider_name]
    return {
        "schema_version": 1,
        "experiment": "db-effort-pairs-1222",
        "issue": 28020,
        "provider_name": provider_name,
        "status": "blocked",
        "mode": "plan-only",
        "requested": {k: provider[k] for k in ("provider", "provider_model", "model", "revision", "speed")},
        "harness": {
            "cli": "opencode",
            "cli_version": "1.19.6",
            "low_args": ["--variant", "low"],
            "default_args": [],
            "display_only_flag_forbidden": "--thinking",
            "effective_fields_required": ["model", "revision", "speed", "thinking"],
            "id_fields_required": ["request", "session", "checkout", "grade"]
        },
        "fixture_archive": fixture_archive,
        "order": {
            "design": "randomized complete blocks with five low-first and five default-first pairs",
            "seed": f"28020:{provider_name}",
            "low_first_blocks": 5,
            "default_first_blocks": 5
        },
        "cache": {
            "root": "cache/effort_pairs",
            "identity": "sha256 of fixed request, fixture, tests, timeouts, grader, CLI, and checkout identity",
            "successful_hit": "reuse without a model call",
            "infrastructure_retry_limit": 1,
            "retain_previous_attempts": True
        },
        "execution": {
            "executable": "swarm-tuner",
            "commands": [],
            "command_status": "not emitted: executable unavailable and command syntax unverified",
            "existing_plan_capacity_only": True,
            "paid_api": False,
            "external_publishing": False,
            "source_checkout_mutations": False,
            "quota_bypass": False
        },
        "blockers": list(provider["blockers"])
    }


def archive_identity(archive_path=FIXTURES):
    path = Path(archive_path)
    return {
        "path": path.resolve().relative_to(ROOT).as_posix(),
        "archive_id": load_archive(path)["archive_id"],
        "sha256": hashlib.sha256(read_regular(path, binary=True)).hexdigest(),
        "fixtures_per_arm": 10
    }


def build_manifest(provider_name, archive_path=FIXTURES):
    if provider_name not in PROVIDERS:
        raise ValueError(f"unknown provider: {provider_name}")
    provider = PROVIDERS[provider_name]
    archive = load_archive(archive_path)
    fixtures = list(archive["fixtures"])
    rng = random.Random(f"28020:{provider_name}")
    rng.shuffle(fixtures)
    orientations = [("low", "default")] * 5 + [("default", "low")] * 5
    rng.shuffle(orientations)
    jobs = []
    for block, (fixture, orientation) in enumerate(zip(fixtures, orientations, strict=True)):
        for arm in orientation:
            identity = cache_identity(provider_name, provider, fixture, arm)
            jobs.append({
                "job_id": f"{provider_name}-{block + 1:02d}-{arm}",
                "position": len(jobs) + 1,
                "block": block + 1,
                "fixture_id": fixture["id"],
                "arm": arm,
                "request_args": identity["request_args"],
                "cache_key": hashlib.sha256(canonical(identity).encode()).hexdigest(),
                "checkout": {
                    "mode": "isolated-ephemeral",
                    "fixture_sha256": identity["fixture_sha256"],
                    "source_checkout_read_only": True,
                    "cleanup_required": True
                },
                "timeout_s": fixture["timeout_s"],
                "tests": {
                    "grader": identity["grader"],
                    "test_sha256": identity["test_sha256"],
                    "timeout_s": fixture["test_timeout_s"]
                }
            })
    manifest = {**fixed_policy(provider_name, archive_identity(archive_path)), "jobs": jobs}
    validate_manifest(manifest, archive_path)
    return manifest


def manifest_cache_identity(manifest, job):
    requested = manifest["requested"]
    harness = manifest["harness"]
    return {
        "schema_version": 1,
        "experiment": manifest["experiment"],
        "provider": manifest["provider_name"],
        "provider_model": requested["provider_model"],
        "revision": requested["revision"],
        "speed": requested["speed"],
        "cli": harness["cli"],
        "cli_version": harness["cli_version"],
        "arm": job["arm"],
        "request_args": job["request_args"],
        "fixture_sha256": job["checkout"]["fixture_sha256"],
        "test_sha256": job["tests"]["test_sha256"],
        "timeout_s": job["timeout_s"],
        "test_timeout_s": job["tests"]["timeout_s"],
        "grader": job["tests"]["grader"],
        "checkout": job["checkout"]["mode"]
    }


def validate_manifest(manifest, archive_path=FIXTURES):
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be a JSON object")
    jobs = manifest.get("jobs", [])
    try:
        return _validate_manifest(manifest, archive_path, jobs)
    except (KeyError, TypeError) as exc:
        raise ValueError(f"malformed manifest: {exc}") from None


def _validate_manifest(manifest, archive_path, jobs):
    if manifest.get("status") != "blocked" or manifest.get("mode") != "plan-only":
        raise ValueError("this offline manifest must remain blocked and plan-only")
    if not isinstance(jobs, list) or len(jobs) != 20 or len({j["job_id"] for j in jobs}) != 20 or len({j["cache_key"] for j in jobs}) != 20:
        raise ValueError("manifest must contain twenty unique jobs and cache keys")
    for arm in ARMS:
        selected = [j for j in jobs if j["arm"] == arm]
        if len(selected) != 10 or len({j["fixture_id"] for j in selected}) != 10:
            raise ValueError(f"arm {arm} must contain each fixture once")
        for job in selected:
            expected = ["--variant", "low"] if arm == "low" else []
            if job["request_args"] != expected or "--thinking" in job["request_args"]:
                raise ValueError("only --variant low may differ; default must omit it")
    pairs = {}
    for job in jobs:
        pairs.setdefault(job["fixture_id"], {})[job["arm"]] = job
    if len(pairs) != 10 or any(set(pair) != set(ARMS) for pair in pairs.values()):
        raise ValueError("fixtures must form ten complete pairs")
    for pair in pairs.values():
        low, default = pair["low"], pair["default"]
        for field in ("fixture_id", "block", "timeout_s"):
            if low[field] != default[field]:
                raise ValueError("paired jobs differ outside thinking")
        if low["checkout"] != default["checkout"] or low["tests"] != default["tests"]:
            raise ValueError("paired checkout and tests must be identical")
    blocks = {}
    for job in jobs:
        blocks.setdefault(job["block"], []).append(job)
    if sorted(blocks) != list(range(1, 11)) or any(sorted(j["arm"] for j in members) != sorted(ARMS) for members in blocks.values()):
        raise ValueError("manifest must contain ten blocks with one low and one default job")
    if sorted(job["position"] for job in jobs) != list(range(1, 21)):
        raise ValueError("job positions must be 1 through 20")
    first = [min(members, key=lambda job: job["position"])["arm"] for members in blocks.values()]
    if first.count("low") != 5 or first.count("default") != 5:
        raise ValueError("arm-first order is not balanced")
    provider_name = manifest.get("provider_name")
    if not isinstance(provider_name, str) or provider_name not in PROVIDERS:
        raise ValueError(f"unknown provider: {provider_name}")
    policy = fixed_policy(provider_name, archive_identity(archive_path))
    changed = sorted(k for k in policy.keys() | (manifest.keys() - {"jobs"})
                     if k not in policy or k not in manifest or canonical(manifest[k]) != canonical(policy[k]))
    if changed:
        raise ValueError(f"fixed policy altered: {', '.join(changed)}")
    archived = {fixture["id"]: fixture for fixture in load_archive(archive_path)["fixtures"]}
    for job in jobs:
        checkout = job.get("checkout") or {}
        tests = job.get("tests") or {}
        fixture = archived.get(job.get("fixture_id"))
        if fixture is None or checkout.get("fixture_sha256") != digest(fixture) or tests.get("test_sha256") != digest(fixture["test_source"]):
            raise ValueError(f"job {job.get('job_id')}: fixture archive digests do not match the committed fixtures")
        if job.get("timeout_s") != 900 or tests.get("timeout_s") != 300:
            raise ValueError("trial and test timeouts must remain fixed")
        if (checkout.get("mode") != "isolated-ephemeral" or checkout.get("source_checkout_read_only") is not True
                or checkout.get("cleanup_required") is not True):
            raise ValueError("every job requires an isolated read-only ephemeral checkout with cleanup")
        if tests.get("grader") != "bench.agentic.run.hidden_pytest":
            raise ValueError("the existing DispatchBench hidden pytest grader is required")
        if job.get("cache_key") != digest(manifest_cache_identity(manifest, job)):
            raise ValueError("cache key does not match the fixed job identity")
    return True


def manifest_text(manifest):
    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    if args.check == args.build:
        parser.error("choose exactly one of --check or --build")
    failed = False
    for provider_name in PROVIDERS:
        text = manifest_text(build_manifest(provider_name))
        path = args.output_dir / f"{provider_name}.manifest.json"
        if args.check:
            try:
                current = read_regular(path)
            except OSError:
                current = None
            if current != text:
                print(f"stale or missing: {path}")
                failed = True
            else:
                print(f"ok: {path}")
        else:
            from bench.run import write_file_atomic
            try:
                write_file_atomic(str(path), text, mode=0o644)
            except OSError as exc:
                raise SystemExit(f"effort_pairs: cannot write {path}: {exc}")
            print(f"wrote: {path}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
