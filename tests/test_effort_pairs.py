import copy
import json
from pathlib import Path

import pytest

from analysis import effort_pairs
from bench import effort_pairs as plan
from bench.agentic import run as agentic

ROOT = Path(__file__).resolve().parents[1]


def receipt(job, manifest, pass_tests=True):
    return {
        "job_id": job["job_id"],
        "provider_name": manifest["provider_name"],
        "fixture_id": job["fixture_id"],
        "arm": job["arm"],
        "cache_key": job["cache_key"],
        "request_args": job["request_args"],
        "effective": {
            "model": manifest["requested"]["provider_model"],
            "revision": manifest["requested"]["revision"],
            "speed": manifest["requested"]["speed"],
            "thinking": job["arm"]
        },
        "ids": {"request": "req-" + job["job_id"], "session": "ses-" + job["job_id"], "checkout": "co-" + job["job_id"], "grade": "gr-" + job["job_id"]},
        "checkout": {"isolated": True, "source_checkout_mutated": False, "fixture_sha256": job["checkout"]["fixture_sha256"], "cleaned_up": True},
        "status": "completed",
        "failures": [],
        "retry_count": 0,
        "wall_s": 10.0 if job["arm"] == "low" else 12.0,
        "usage": {"input_tokens": 100, "output_tokens": 50 if job["arm"] == "low" else 60},
        "cost_usd": None,
        "quota": {"plan": "existing", "unit": "credits", "before": 20, "after": 19},
        "tests": {
            "grader": job["tests"]["grader"],
            "test_sha256": job["tests"]["test_sha256"],
            "timeout_s": job["tests"]["timeout_s"],
            "ran": True,
            "passed": 2 if pass_tests else 1,
            "total": 2
        }
    }


def test_archived_manifests_are_deterministic_and_matched():
    archive = plan.load_archive()
    assert len(archive["fixtures"]) == 10
    assert len({fixture["category"] for fixture in archive["fixtures"]}) >= 8
    for name in plan.PROVIDERS:
        manifest = plan.build_manifest(name)
        assert plan.validate_manifest(manifest)
        assert (plan.OUTPUT / f"{name}.manifest.json").read_text() == plan.manifest_text(manifest)
        assert len(manifest["jobs"]) == 20
        assert {job["fixture_id"] for job in manifest["jobs"] if job["arm"] == "low"} == {fixture["id"] for fixture in archive["fixtures"]}
        assert manifest["execution"]["commands"] == []
        assert manifest["execution"]["paid_api"] is False


def test_only_thinking_changes_inside_each_pair():
    for name in plan.PROVIDERS:
        manifest = plan.build_manifest(name)
        for block in range(1, 11):
            pair = [job for job in manifest["jobs"] if job["block"] == block]
            assert len(pair) == 2
            low = next(job for job in pair if job["arm"] == "low")
            default = next(job for job in pair if job["arm"] == "default")
            assert low["request_args"] == ["--variant", "low"]
            assert default["request_args"] == []
            assert low["cache_key"] != default["cache_key"]
            assert low["tests"] == default["tests"]
            assert low["checkout"] == default["checkout"]


@pytest.mark.parametrize("fixture", plan.load_archive()["fixtures"], ids=lambda fixture: fixture["id"])
def test_archived_reference_passes_existing_dispatchbench_grader(fixture, tmp_path):
    candidate = tmp_path / "candidate"
    reference = tmp_path / "reference"
    candidate.mkdir()
    reference.mkdir()
    (candidate / "app.py").write_text("\n".join(fixture["reference"]) + "\n")
    (reference / "app.py").write_text("\n".join(fixture["reference"]) + "\n")
    hidden = tmp_path / "test_hidden.py"
    hidden.write_text("\n".join(fixture["test_source"]) + "\n")
    result = agentic.hidden_pytest(str(candidate), str(reference), str(hidden))
    assert result["ok"], result


def test_manifest_rejects_tampered_cache_key_and_policy():
    manifest = plan.build_manifest("fireworks-nexus-ultra-fast")
    tampered = copy.deepcopy(manifest)
    tampered["jobs"][0]["cache_key"] = "deadbeef"
    with pytest.raises(ValueError, match="cache key does not match"):
        plan.validate_manifest(tampered)
    unlocked = copy.deepcopy(manifest)
    unlocked["execution"]["commands"] = ["swarm-tuner run"]
    with pytest.raises(ValueError, match="fixed policy altered: execution"):
        plan.validate_manifest(unlocked)
    for section, field, value in [("requested", "speed", "slow"), ("harness", "cli_version", "9.9.9"),
                                  ("harness", "id_fields_required", []), ("execution", "paid_api", 0),
                                  ("order", "seed", "other"), ("cache", "root", "elsewhere"),
                                  ("fixture_archive", "sha256", "0" * 64), ("fixture_archive", "path", "other.json"),
                                  ("fixture_archive", "archive_id", "other")]:
        changed = copy.deepcopy(manifest)
        changed[section][field] = value
        for job in changed["jobs"]:   # keys recomputed to match the edit must not hide it
            job["cache_key"] = plan.digest(plan.manifest_cache_identity(changed, job))
        with pytest.raises(ValueError, match=f"fixed policy altered: {section}"):
            plan.validate_manifest(changed)


@pytest.mark.parametrize("value", [None, "x", []])
def test_manifest_rejects_a_fixture_archive_of_the_wrong_type(value):
    manifest = plan.build_manifest("fireworks-nexus-ultra-fast")
    manifest["fixture_archive"] = value
    with pytest.raises(ValueError, match="fixed policy altered: fixture_archive"):
        plan.validate_manifest(manifest)


def test_jobs_must_carry_the_committed_fixture_archive_digests():
    manifest = plan.build_manifest("opencode-go-fast")
    def tamper(mutate):
        changed = copy.deepcopy(manifest)
        fixture_id = changed["jobs"][0]["fixture_id"]
        for job in changed["jobs"]:
            if job["fixture_id"] == fixture_id:
                mutate(job)
            job["cache_key"] = plan.digest(plan.manifest_cache_identity(changed, job))
        with pytest.raises(ValueError, match="fixture archive digests"):
            plan.validate_manifest(changed)
    tamper(lambda job: job.update(fixture_id="ghost-" + job["fixture_id"]))
    tamper(lambda job: job["checkout"].update(fixture_sha256="f" * 64))
    tamper(lambda job: job["tests"].update(test_sha256="e" * 64))


def test_manifest_rejects_altered_block_and_position_layout():
    manifest = plan.build_manifest("opencode-go-fast")
    for field, value in (("block", 2), ("position", 1)):
        changed = copy.deepcopy(manifest)
        for job in changed["jobs"]:
            if field == "block":
                if job["block"] == 1:
                    job["block"] = value
            else:
                job["position"] = value
        with pytest.raises(ValueError, match="blocks with one low|positions must be"):
            plan.validate_manifest(changed)


def test_offline_analysis_reports_paired_changes_failures_and_unmeasured_cost():
    manifest = plan.build_manifest("fireworks-nexus-ultra-fast")
    rows = []
    for index, job in enumerate(manifest["jobs"]):
        passed = index % 4 != 0 if job["arm"] == "low" else index % 3 != 0
        row = receipt(job, manifest, passed)
        if index == 0:
            row["failures"] = [{"type": "infrastructure", "message": "offline synthetic failure"}]
            row["retry_count"] = 1
        rows.append(row)
    result = effort_pairs.analyze(manifest, rows)
    assert result["status"] == "complete"
    assert result["paired"]["complete_pairs"] == 10
    assert sum(result["paired"]["changes"].values()) == 10
    assert result["paired"]["solved_low_minus_default"][0] == pytest.approx(result["arms"]["low"]["solved"] / 10 - result["arms"]["default"]["solved"] / 10)
    assert result["arms"]["low"]["failures"] == 1
    assert result["arms"]["low"]["retries"] == 1
    assert result["arms"]["low"]["output_tokens_per_s"] == pytest.approx(5)
    assert result["cost_usd_total"] is None
    assert len(result["arms"]["low"]["quota"]) == 10
    assert "small pilot" in result["interpretation"]


def test_existing_dispatchbench_cache_reuses_hits_and_retries_infrastructure_once(tmp_path):
    manifest = plan.build_manifest("fireworks-nexus-ultra-fast")
    job = manifest["jobs"][0]
    path = plan.cache_path(tmp_path, job)
    path.parent.mkdir(parents=True)
    assert plan.cache_state_for(tmp_path, job) == (None, None)
    path.write_text(json.dumps({"error": "connection reset", "error_type": "infrastructure", "is_error": True, "retry_count": 0}))
    assert plan.cache_state_for(tmp_path, job)[0] is None
    path.write_text(json.dumps({"error": "connection reset", "error_type": "infrastructure", "is_error": True, "retry_count": 1}))
    assert plan.cache_state_for(tmp_path, job)[0] == "cached"
    path.write_text(json.dumps({"error": None, "is_error": False, "wall_s": 10.0}))
    assert plan.cache_state_for(tmp_path, job)[0] == "cached"


def test_ignored_thinking_flag_is_rejected():
    manifest = plan.build_manifest("fireworks-nexus-ultra-fast")
    job = next(job for job in manifest["jobs"] if job["arm"] == "low")
    row = receipt(job, manifest)
    row["effective"]["thinking"] = "default"
    with pytest.raises(ValueError, match="ignored or mismatched thinking"):
        effort_pairs.validate_row(row, manifest)


def test_default_arm_must_omit_variant_and_record_effective_default():
    manifest = plan.build_manifest("fireworks-nexus-ultra-fast")
    job = next(job for job in manifest["jobs"] if job["arm"] == "default")
    row = receipt(job, manifest)
    row["request_args"] = ["--variant", "low"]
    with pytest.raises(ValueError, match="sent arguments"):
        effort_pairs.validate_row(row, manifest)


def test_missing_effective_ids_and_nonisolated_checkout_are_rejected():
    manifest = plan.build_manifest("opencode-go-fast")
    row = receipt(manifest["jobs"][0], manifest)
    row["ids"]["request"] = ""
    with pytest.raises(ValueError, match="IDs are required"):
        effort_pairs.validate_row(row, manifest)
    row = receipt(manifest["jobs"][0], manifest)
    row["checkout"]["isolated"] = False
    with pytest.raises(ValueError, match="isolated checkout"):
        effort_pairs.validate_row(row, manifest)


def test_empty_and_partial_analyses_do_not_invent_measurements():
    manifest = plan.build_manifest("opencode-go-fast")
    empty = effort_pairs.analyze(manifest, [])
    assert empty["status"] == "not_run"
    assert empty["cost_usd_total"] is None
    assert "No trial receipts exist" in effort_pairs.render([empty])
    row = receipt(manifest["jobs"][0], manifest)
    partial = effort_pairs.analyze(manifest, [row])
    assert partial["status"] == "partial"
    assert partial["paired"]["complete_pairs"] == 0
    assert len(partial["paired"]["missing_jobs"]) == 19


def test_zero_dollar_receipt_is_complete_not_missing():
    manifest = plan.build_manifest("fireworks-nexus-ultra-fast")
    row = receipt(manifest["jobs"][0], manifest)
    row["cost_usd"] = 0
    result = effort_pairs.analyze(manifest, [row])
    assert result["arms"][row["arm"]]["cost_complete"] is True
    assert result["cost_usd_total"] == 0


def test_mutating_a_manifest_blockers_list_is_detected_and_does_not_pollute_providers():
    manifest = plan.build_manifest("opencode-go-fast")
    original = list(plan.PROVIDERS["opencode-go-fast"]["blockers"])
    manifest["blockers"].append("tampered")
    with pytest.raises(ValueError, match="fixed policy altered: blockers"):
        plan.validate_manifest(manifest)
    assert plan.PROVIDERS["opencode-go-fast"]["blockers"] == original


def test_manifest_rejects_positions_that_break_block_arm_first_balance():
    manifest = plan.build_manifest("opencode-go-fast")
    lows = sorted((job for job in manifest["jobs"] if job["arm"] == "low"), key=lambda job: job["block"])
    defaults = sorted((job for job in manifest["jobs"] if job["arm"] == "default"), key=lambda job: job["block"])
    for position, job in enumerate(lows + defaults, 1):
        job["position"] = position
    with pytest.raises(ValueError, match="arm-first order is not balanced"):
        plan.validate_manifest(manifest)


def test_validate_manifest_refuses_malformed_jobs_instead_of_crashing():
    manifest = plan.build_manifest("opencode-go-fast")
    broken = copy.deepcopy(manifest)
    del broken["jobs"][5]["block"]
    with pytest.raises(ValueError, match="malformed manifest"):
        plan.validate_manifest(broken)
    broken = copy.deepcopy(manifest)
    broken["jobs"][3]["position"] = "x"
    with pytest.raises(ValueError, match="malformed manifest"):
        plan.validate_manifest(broken)


def test_missing_cost_is_unmeasured_and_unhashable_job_id_is_rejected():
    manifest = plan.build_manifest("fireworks-nexus-ultra-fast")
    row = receipt(manifest["jobs"][0], manifest)
    del row["cost_usd"]
    assert effort_pairs.validate_row(row, manifest) is True
    result = effort_pairs.analyze(manifest, [row])
    assert result["arms"][row["arm"]]["cost_complete"] is False
    assert result["arms"][row["arm"]]["cost_usd_total"] is None
    assert result["cost_usd_total"] is None
    row["job_id"] = []
    with pytest.raises(ValueError, match="unknown or malformed job receipt"):
        effort_pairs.validate_row(row, manifest)


def test_read_rows_rejects_deeply_nested_and_non_object_rows(tmp_path):
    bad = tmp_path / "rows.jsonl"
    bad.write_text("[" * 50000 + "1" + "]" * 50000 + "\n")
    with pytest.raises(ValueError, match="malformed row"):
        effort_pairs.read_rows(bad)
    bad.write_text("[1, 2]\n")
    with pytest.raises(ValueError, match="expected a JSON object"):
        effort_pairs.read_rows(bad)
