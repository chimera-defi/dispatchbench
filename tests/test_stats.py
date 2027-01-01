"""Bootstrap correctness: optimized paths are checked against small brute-force resamplers."""
import math
import random

import pytest

from analysis import stats


def clear_caches():
    stats._HIER_CACHE.clear()
    stats._PAIRED_CACHE.clear()


def hier_reference(cells, n_boot=stats.N_BOOT, seed=0):
    rng = random.Random(seed)
    keys = sorted(cells)
    point = sum(sum(v) for v in cells.values()) / sum(len(v) for v in cells.values())
    out = []
    for _ in range(n_boot):
        total = n = 0
        for k in (rng.choice(keys) for _ in keys):
            v = cells[k]
            for _ in v:
                total += v[rng.randrange(len(v))]
                n += 1
        out.append(total / n)
    out.sort()
    return point, out[math.ceil(0.025 * n_boot) - 1], out[math.ceil(0.975 * n_boot) - 1]


def paired_reference(a, b, n_boot=stats.N_BOOT, seed=0):
    rng = random.Random(seed)
    keys = sorted(set(a) & set(b))
    mean = lambda c, ks: sum(sum(c[k]) for k in ks) / sum(len(c[k]) for k in ks)
    point = mean(a, keys) - mean(b, keys)
    out = []
    for _ in range(n_boot):
        ks = [rng.choice(keys) for _ in keys]
        ra = [a[k][rng.randrange(len(a[k]))] for k in ks for _ in a[k]]
        rb = [b[k][rng.randrange(len(b[k]))] for k in ks for _ in b[k]]
        out.append(sum(ra) / len(ra) - sum(rb) / len(rb))
    out.sort()
    return point, out[math.ceil(0.025 * n_boot) - 1], out[math.ceil(0.975 * n_boot) - 1], len(keys)


def test_hier_boot_matches_bruteforce_reference_on_small_uneven_inputs():
    cases = [
        ({"a": [0, 1]}, 2, 0),
        ({"only": [0, 1, 1]}, 40, 3),
        ({"b": [1, 0], "a": [0, 1, 0], "c": [1]}, 100, 0),
        ({"p1": [0, 0, 1, 1], "p2": [1], "p3": [0, 1], "p4": [1, 1, 0]}, 39, 2),
    ]
    for cells, n_boot, seed in cases:
        clear_caches()
        assert stats.hier_boot(cells, n_boot, seed) == hier_reference(cells, n_boot, seed)


def test_paired_boot_matches_bruteforce_reference_on_small_uneven_inputs():
    cases = [
        ({"p2": [0, 1], "p1": [1, 1, 0], "x": [0]},
         {"p2": [1, 1], "p1": [0, 1], "z": [1]}, 40, 0),
        ({"only": [0, 1, 1], "extra": [0]},
         {"only": [1, 0], "other": [1]}, 100, 4),
    ]
    for a, b, n_boot, seed in cases:
        clear_caches()
        assert stats.paired_boot(a, b, n_boot, seed) == paired_reference(a, b, n_boot, seed)


def test_boot_many_matches_reference_in_parallel_and_serial(monkeypatch):
    cells_list = [
        {"a": [0, 1], "b": [1, 0]},
        {"x": [0, 1], "y": [1, 1]},
        {"only": [0, 1, 0]},
    ]
    pairs = [
        ({"a": [0, 1], "b": [1, 0]}, {"a": [1, 1], "b": [0, 1]}),
        ({"x": [0, 1, 1]}, {"x": [1, 0]}),
        ({"a": [0, 1], "b": [1, 0]}, {"a": [1, 1], "b": [0, 1]}),
    ]
    clear_caches()
    stats.hier_boot_many(cells_list)
    parallel_hier = [stats._HIER_CACHE[stats._hier_key(c)] for c in cells_list]
    parallel_pairs = stats.paired_boot_many(pairs)
    clear_caches()
    monkeypatch.setattr(stats.os, "cpu_count", lambda: 1)
    stats.hier_boot_many(cells_list)
    serial_hier = [stats._HIER_CACHE[stats._hier_key(c)] for c in cells_list]
    serial_pairs = stats.paired_boot_many(pairs)
    assert parallel_hier == serial_hier == [hier_reference(c) for c in cells_list]
    assert parallel_pairs == serial_pairs == [paired_reference(a, b) for a, b in pairs]


def test_paired_boot_preserves_bruteforce_float_summation():
    a = {"p1": [0.1, 0.7, 0.3], "p2": [0.2, 0.9], "p3": [0.4, 0.6, 0.8]}
    b = {"p1": [0.5, 0.2, 0.9], "p2": [0.7, 0.1], "p3": [0.3, 0.8, 0.4]}
    clear_caches()
    assert stats.paired_boot(a, b, 1000, 0) == paired_reference(a, b, 1000, 0)
    clear_caches()
    assert stats.paired_boot_many([(a, b), (a, b)])[0] == paired_reference(a, b)


@pytest.mark.parametrize("cells", [{}, {"a": []}, {"a": [1], "b": []}])
def test_hier_boot_rejects_empty_inputs(cells):
    with pytest.raises(ValueError):
        stats.hier_boot(cells)


@pytest.mark.parametrize("a,b", [
    ({}, {}),
    ({"a": [1]}, {"b": [0]}),
    ({"a": [], "b": [1]}, {"a": [1], "b": [0]}),
    ({"a": [1], "b": [1]}, {"a": [], "b": [0]}),
])
def test_paired_boot_rejects_empty_inputs(a, b):
    with pytest.raises(ValueError):
        stats.paired_boot(a, b)


@pytest.mark.parametrize("n_boot", [0, -1, 2.0, True, "2"])
def test_bootstraps_reject_nonpositive_resample_counts(n_boot):
    with pytest.raises(ValueError):
        stats.hier_boot({"a": [1]}, n_boot)
    with pytest.raises(ValueError):
        stats.paired_boot({"a": [1]}, {"a": [0]}, n_boot)


def test_bootstraps_reject_non_finite_or_non_numeric_cells():
    bad = [float("nan"), float("inf"), "x", None]
    for v in bad:
        with pytest.raises(ValueError):
            stats.hier_boot({"a": [v, 1]}, 10, 0)
        with pytest.raises(ValueError):
            stats.paired_boot({"a": [v, 1]}, {"a": [0, 1]}, 10, 0)


def test_p90_rejects_empty_input_and_accepts_one_value():
    assert stats.p90([7]) == 7
    with pytest.raises(ValueError):
        stats.p90([])


@pytest.mark.parametrize("xs", [
    [float("nan")],
    [float("nan"), 1.0, 2.0],
    [float("inf"), 1.0],
    ["oops"],
    [True],
])
def test_p90_rejects_non_finite_or_non_numeric_values(xs):
    with pytest.raises(ValueError):
        stats.p90(xs)


@pytest.mark.parametrize("exc_type", [AssertionError, RuntimeError])
def test_paired_boot_many_falls_back_to_serial_when_processes_cannot_start(monkeypatch, exc_type):
    pairs = [
        ({"a": [0, 1], "b": [1, 0]}, {"a": [1, 1], "b": [0, 1]}),
        ({"x": [0, 1, 1]}, {"x": [1, 0]}),
    ]

    def broken_pool(*args, **kwargs):
        raise exc_type("daemonic processes cannot spawn children")

    monkeypatch.setattr(stats.concurrent.futures, "ProcessPoolExecutor", broken_pool)
    clear_caches()
    assert stats.paired_boot_many(pairs) == [paired_reference(a, b) for a, b in pairs]
