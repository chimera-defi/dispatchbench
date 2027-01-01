"""Hierarchical bootstrap and small helpers. Standard library only."""
import concurrent.futures, os
from decimal import Decimal
from fractions import Fraction
import math
import random
import statistics

N_BOOT = 10_000


_HIER_CACHE = {}
_PAIRED_CACHE = {}


def _boot_bounds(out, n_boot):
    """Empirical-CDF 2.5% and 97.5% order statistics."""
    return out[(n_boot + 39) // 40 - 1], out[(39 * n_boot + 39) // 40 - 1]


def _require_n_boot(n_boot):
    if not isinstance(n_boot, int) or isinstance(n_boot, bool) or n_boot < 1:
        raise ValueError("n_boot must be a positive integer")


def _check_finite_value(v):
    if not isinstance(v, (int, float, Decimal, Fraction)):
        return False
    if isinstance(v, int):
        return True
    try:
        return math.isfinite(v)
    except (TypeError, ValueError, OverflowError):
        return False


def _require_finite_values(values, what):
    if any(not _check_finite_value(x) for v in values for x in v):
        raise ValueError(f"{what} must contain finite numbers")


def _require_cells(cells, n_boot):
    _require_n_boot(n_boot)
    if not cells:
        raise ValueError("cells must contain at least one problem")
    if any(len(v) == 0 for v in cells.values()):
        raise ValueError("cells must not contain empty attempt lists")
    _require_finite_values(cells.values(), "cells")


def _paired_keys(a, b):
    keys = sorted(set(a) & set(b))
    if not keys:
        raise ValueError("paired bootstrap needs at least one shared problem")
    if any(len(a[k]) == 0 or len(b[k]) == 0 for k in keys):
        raise ValueError("paired bootstrap cells must not contain empty attempt lists")
    _require_finite_values([a[k] for k in keys], "paired bootstrap cells")
    _require_finite_values([b[k] for k in keys], "paired bootstrap cells")
    return keys


def _hier_key(cells, n_boot=N_BOOT, seed=0):
    return (n_boot, seed, tuple((k, tuple(v)) for k, v in sorted(cells.items())))


def hier_boot(cells, n_boot=N_BOOT, seed=0):
    """cells: {problem: [0/1, ...]}. Resample problems, then attempts within each drawn problem.
    Returns (point, lo, hi) for the pooled pass rate, 95% percentile interval."""
    _require_cells(cells, n_boot)
    ck = _hier_key(cells, n_boot, seed)
    hit = _HIER_CACHE.get(ck)
    if hit is not None:
        return hit
    rng = random.Random(seed); keys = sorted(cells)
    point = sum(sum(v) for v in cells.values()) / sum(len(v) for v in cells.values())
    entries = [(tuple(cells[k]), len(cells[k]), len(cells[k]).bit_length()) for k in keys]
    nk = len(keys); kk = nk.bit_length(); gb = rng.getrandbits
    out = []; append = out.append
    for _ in range(n_boot):
        s = n = 0
        for _i in range(nk):
            r = gb(kk)
            while r >= nk: r = gb(kk)
            v, lv, k = entries[r]
            n += lv
            for _j in range(lv):
                x = gb(k)
                while x >= lv: x = gb(k)
                s += v[x]
        append(s / n)
    out.sort()
    res = (point, *_boot_bounds(out, n_boot))
    _HIER_CACHE[ck] = res
    return res


def _paired_key(a, b, n_boot=N_BOOT, seed=0):
    keys = sorted(set(a) & set(b))
    return (n_boot, seed, tuple((k, tuple(a[k])) for k in keys), tuple((k, tuple(b[k])) for k in keys))


def paired_boot(a, b, n_boot=N_BOOT, seed=0):
    """Difference in pass rate a - b on the problems both have. The same problems are drawn for both configs in each
    resample; attempts are resampled within each config. Returns (point, lo, hi, n_problems)."""
    _require_n_boot(n_boot)
    keys = _paired_keys(a, b)
    ck = _paired_key(a, b, n_boot, seed)
    hit = _PAIRED_CACHE.get(ck)
    if hit is not None:
        return hit
    rng = random.Random(seed)
    mean = lambda c, ks: sum(sum(c[k]) for k in ks) / sum(len(c[k]) for k in ks)
    point = mean(a, keys) - mean(b, keys); out = []
    av = [a[k] for k in keys]; bv = [b[k] for k in keys]
    al = [len(v) for v in av]; bl = [len(v) for v in bv]; nk = len(keys)
    ka = [n.bit_length() for n in al]; kb = [n.bit_length() for n in bl]; kk = nk.bit_length(); gb = rng.getrandbits
    generic = any(x not in (0, 1) for v in av + bv for x in v)

    def draw(vals, lens, bits, idx):
        total = n = 0; drawn = [] if generic else None
        for j in idx:
            v = vals[j]; lv = lens[j]; kj = bits[j]; n += lv
            for _j in range(lv):
                x = gb(kj)
                while x >= lv: x = gb(kj)
                if generic: drawn.append(v[x])
                else: total += v[x]
        return (sum(drawn) if generic else total), n

    for _ in range(n_boot):
        idx = []
        for _i in range(nk):
            r = gb(kk)
            while r >= nk: r = gb(kk)
            idx.append(r)
        sa, na = draw(av, al, ka, idx)
        sb, nb = draw(bv, bl, kb, idx)
        out.append(sa / na - sb / nb)
    out.sort()
    res = (point, *_boot_bounds(out, n_boot), len(keys))
    _PAIRED_CACHE[ck] = res
    return res


def _side_plan(sigs, lens, offsets):
    """Binary signatures -> (per-sig mask lookups, distinct mask count positions); None if values are not 0/1."""
    if any(x not in (0, 1) for sig in sigs for v in sig for x in v):
        return None
    nk = len(lens)
    masks_per = []
    for sig in sigs:
        masks = []
        for j in range(nk):
            m = 0
            for x, bit in enumerate(sig[j]):
                if bit:
                    m |= 1 << x
            masks.append(m)
        masks_per.append(masks)
    index_for = [{} for _ in range(nk)]
    mask_positions = []
    for j in range(nk):
        base = offsets[j]
        for masks in masks_per:
            m = masks[j]
            if m not in index_for[j]:
                index_for[j][m] = len(mask_positions)
                mask_positions.append(tuple(base + b for b in range(lens[j]) if (m >> b) & 1))
    plans = [tuple(index_for[j][m] for j, m in enumerate(masks)) for masks in masks_per]
    return plans, mask_positions


def _scores_for(al, bl, a_sigs, b_sigs):
    """Per-bootstrap attempt sums for each distinct binary/generic cell signature; same draw order as paired_boot."""
    nk = len(al)
    a_off = []
    pos = 0
    for lv in al:
        a_off.append(pos); pos += lv
    a_total = pos
    a_plan = _side_plan(a_sigs, al, a_off)
    b_off = []
    pos = 0
    for lv in bl:
        b_off.append(pos); pos += lv
    b_total = pos
    b_plan = _side_plan(b_sigs, bl, b_off)
    a_scores = [[0] * N_BOOT for _ in a_sigs]
    b_scores = [[0] * N_BOOT for _ in b_sigs]
    na_list = [0] * N_BOOT
    nb_list = [0] * N_BOOT
    ka = [n.bit_length() for n in al]
    kb = [n.bit_length() for n in bl]
    kk = nk.bit_length()
    rng = random.Random(0); gb = rng.getrandbits

    def draw_side(idx, lens, off, bits, sigs, plan, total):
        if plan is not None:
            plans, mpos = plan
            counts = [0] * total
            n = 0
            for j in idx:
                lv = lens[j]; kj = bits[j]; n += lv; base = off[j]
                for _ in range(lv):
                    x = gb(kj)
                    while x >= lv: x = gb(kj)
                    counts[base + x] += 1
            cv = []
            add_cv = cv.append
            for ps in mpos:
                z = 0
                for p in ps: z += counts[p]
                add_cv(z)
            sums = []
            add_sum = sums.append
            for s_plan in plans:
                z = 0
                for ci in s_plan: z += cv[ci]
                add_sum(z)
            return sums, n
        seq = []
        n = 0
        for j in idx:
            lv = lens[j]; kj = bits[j]; n += lv
            for _ in range(lv):
                x = gb(kj)
                while x >= lv: x = gb(kj)
                seq.append((j, x))
        sums = []
        add_sum = sums.append
        for sig in sigs:
            add_sum(sum([sig[j][x] for j, x in seq]))
        return sums, n

    for t in range(N_BOOT):
        idx = []
        add_idx = idx.append
        for _ in range(nk):
            r = gb(kk)
            while r >= nk: r = gb(kk)
            add_idx(r)
        sums, na_list[t] = draw_side(idx, al, a_off, ka, a_sigs, a_plan, a_total)
        for si, z in enumerate(sums): a_scores[si][t] = z
        sums, nb_list[t] = draw_side(idx, bl, b_off, kb, b_sigs, b_plan, b_total)
        for si, z in enumerate(sums): b_scores[si][t] = z
    return a_scores, b_scores, na_list, nb_list


def _scores_hier(lens, sigs):
    """Per-bootstrap attempt sums in hier_boot's draw order (each problem draw immediately followed by its attempts)."""
    nk = len(lens)
    off = []
    pos = 0
    for lv in lens:
        off.append(pos); pos += lv
    total = pos
    plan = _side_plan(sigs, lens, off)
    scores = [[0] * N_BOOT for _ in sigs]
    totals = [0] * N_BOOT
    ka = [n.bit_length() for n in lens]
    kk = nk.bit_length()
    rng = random.Random(0); gb = rng.getrandbits
    for t in range(N_BOOT):
        if plan is not None:
            plans, mpos = plan
            counts = [0] * total
            n = 0
            for _ in range(nk):
                r = gb(kk)
                while r >= nk: r = gb(kk)
                lv = lens[r]; kj = ka[r]; n += lv; base = off[r]
                for _ in range(lv):
                    x = gb(kj)
                    while x >= lv: x = gb(kj)
                    counts[base + x] += 1
            totals[t] = n
            cv = []
            add_cv = cv.append
            for ps in mpos:
                z = 0
                for p in ps: z += counts[p]
                add_cv(z)
            for si, s_plan in enumerate(plans):
                z = 0
                for ci in s_plan: z += cv[ci]
                scores[si][t] = z
        else:
            seq = []
            n = 0
            for _ in range(nk):
                r = gb(kk)
                while r >= nk: r = gb(kk)
                lv = lens[r]; kj = ka[r]; n += lv
                for _ in range(lv):
                    x = gb(kj)
                    while x >= lv: x = gb(kj)
                    seq.append((r, x))
            totals[t] = n
            for si, sig in enumerate(sigs):
                z = 0
                for r, x in seq: z += sig[r][x]
                scores[si][t] = z
    return scores, totals


def _hier_shape_job(job):
    (_nk, lens), g = job
    scores, totals = _scores_hier(lens, g["sigs"])
    out = []
    for ck, point, si in g["items"]:
        sc = scores[si]
        vals = [sc[t] / totals[t] for t in range(N_BOOT)]
        vals.sort()
        out.append((ck, (point, *_boot_bounds(vals, N_BOOT))))
    return out


def _paired_shape_job(job):
    (nk, al, bl), g = job
    a_scores, b_scores, na, nb = _scores_for(al, bl, g["a"], g["b"])
    out = []
    for ck, ai, bi in g["items"]:
        av = g["a"][ai]; bv = g["b"][bi]
        sa = a_scores[ai]; sb = b_scores[bi]
        vals = [sa[t] / na[t] - sb[t] / nb[t] for t in range(N_BOOT)]
        vals.sort()
        point = (sum(sum(v) for v in av) / sum(len(v) for v in av)
                 - sum(sum(v) for v in bv) / sum(len(v) for v in bv))
        out.append((ck, (point, *_boot_bounds(vals, N_BOOT), nk)))
    return out


def _run_jobs(job_fn, jobs):
    """Run shape jobs across up to 8 workers; fall back in-process if processes cannot start."""
    workers = min(8, os.cpu_count() or 1, len(jobs))
    if workers >= 2:
        try:
            with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
                return [out for out in pool.map(job_fn, jobs)]
        except (OSError, AssertionError, PermissionError, RuntimeError, concurrent.futures.process.BrokenProcessPool):
            pass
    return [job_fn(job) for job in jobs]


def hier_boot_many(cells_list):
    """Compute independent hier_boot calls grouped by cell shape, filling the cache; matches calling hier_boot in order."""
    pending = {}
    for cells in cells_list:
        _require_cells(cells, N_BOOT)
        ck = _hier_key(cells)
        if ck not in _HIER_CACHE and ck not in pending:
            pending[ck] = dict(cells)
    if not pending:
        return
    groups = {}
    for ck, cells in pending.items():
        keys = sorted(cells)
        lens = tuple(len(cells[k]) for k in keys)
        sig = tuple(tuple(cells[k]) for k in keys)
        g = groups.setdefault((len(keys), lens), {"sigs": [], "idx": {}, "items": []})
        if sig not in g["idx"]:
            g["idx"][sig] = len(g["sigs"])
            g["sigs"].append(sig)
        point = sum(sum(v) for v in cells.values()) / sum(len(v) for v in cells.values())
        g["items"].append((ck, point, g["idx"][sig]))
    jobs = [(shape, {k: v for k, v in g.items() if k != "idx"}) for shape, g in groups.items()]
    for chunk in _run_jobs(_hier_shape_job, jobs):
        for ck, res in chunk:
            _HIER_CACHE[ck] = res


def paired_boot_many(pairs):
    """Run independent paired_boot calls grouped by cell shape; results are identical to calling paired_boot in order."""
    if len(pairs) < 2:
        return [paired_boot(a, b) for a, b in pairs]
    pending = {}
    keys = []
    for a, b in pairs:
        _paired_keys(a, b)
        ck = _paired_key(a, b)
        keys.append(ck)
        if ck not in _PAIRED_CACHE and ck not in pending:
            pending[ck] = (a, b)
    if not pending:
        return [_PAIRED_CACHE[ck] for ck in keys]
    groups = {}
    for ck, (a, b) in pending.items():
        ks = sorted(set(a) & set(b))
        av = tuple(tuple(a[k]) for k in ks)
        bv = tuple(tuple(b[k]) for k in ks)
        al = tuple(len(v) for v in av)
        bl = tuple(len(v) for v in bv)
        g = groups.setdefault((len(ks), al, bl), {"a": [], "a_idx": {}, "b": [], "b_idx": {}, "items": []})
        if av not in g["a_idx"]:
            g["a_idx"][av] = len(g["a"])
            g["a"].append(av)
        if bv not in g["b_idx"]:
            g["b_idx"][bv] = len(g["b"])
            g["b"].append(bv)
        g["items"].append((ck, g["a_idx"][av], g["b_idx"][bv]))
    jobs = [(shape, {k: v for k, v in g.items() if k not in ("a_idx", "b_idx")}) for shape, g in groups.items()]
    for chunk in _run_jobs(_paired_shape_job, jobs):
        for ck, res in chunk:
            _PAIRED_CACHE[ck] = res
    return [_PAIRED_CACHE[ck] if ck in _PAIRED_CACHE else paired_boot(*pair) for ck, pair in zip(keys, pairs)]


def _finite_number(x):
    if isinstance(x, bool) or not isinstance(x, (int, float, Decimal, Fraction)):
        return False
    if isinstance(x, int):
        return True
    try:
        return math.isfinite(x)
    except (TypeError, ValueError, OverflowError):
        return False


def p90(xs):
    """90th percentile, linear interpolation between order statistics (statistics.quantiles 'inclusive')."""
    if len(xs) == 0:
        raise ValueError("p90 needs at least one value")
    if any(not _finite_number(x) for x in xs):
        raise ValueError("p90 values must be finite numbers")
    return statistics.quantiles(xs, n=10, method="inclusive")[8] if len(xs) > 1 else xs[0]
