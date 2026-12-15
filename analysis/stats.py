"""Hierarchical bootstrap and small helpers. Standard library only."""
import random
import statistics

N_BOOT = 10_000


_HIER_CACHE = {}
_PAIRED_CACHE = {}


def hier_boot(cells, n_boot=N_BOOT, seed=0):
    """cells: {problem: [0/1, ...]}. Resample problems, then attempts within each drawn problem.
    Returns (point, lo, hi) for the pooled pass rate, 95% percentile interval."""
    ck = (n_boot, seed, tuple((k, tuple(v)) for k, v in sorted(cells.items())))
    hit = _HIER_CACHE.get(ck)
    if hit is not None:
        return hit
    rng = random.Random(seed); keys = sorted(cells)
    point = sum(sum(v) for v in cells.values()) / sum(len(v) for v in cells.values())
    vals = [cells[k] for k in keys]; lens = [len(v) for v in vals]; nk = len(keys)
    kb = [n.bit_length() for n in lens]; kk = nk.bit_length(); gb = rng.getrandbits
    out = []
    for _ in range(n_boot):
        s = n = 0
        for _i in range(nk):
            r = gb(kk)
            while r >= nk: r = gb(kk)
            v = vals[r]; lv = lens[r]; k = kb[r]
            n += lv
            for _j in range(lv):
                x = gb(k)
                while x >= lv: x = gb(k)
                s += v[x]
        out.append(s / n)
    out.sort()
    res = (point, out[int(0.025 * n_boot)], out[int(0.975 * n_boot) - 1])
    _HIER_CACHE[ck] = res
    return res


def paired_boot(a, b, n_boot=N_BOOT, seed=0):
    """Difference in pass rate a - b on the problems both have. The same problems are drawn for both configs in each
    resample; attempts are resampled within each config. Returns (point, lo, hi, n_problems)."""
    ck = (n_boot, seed, tuple((k, tuple(a[k])) for k in sorted(set(a) & set(b))),
          tuple((k, tuple(b[k])) for k in sorted(set(a) & set(b))))
    hit = _PAIRED_CACHE.get(ck)
    if hit is not None:
        return hit
    rng = random.Random(seed); keys = sorted(set(a) & set(b))
    mean = lambda c, ks: sum(sum(c[k]) for k in ks) / sum(len(c[k]) for k in ks)
    point = mean(a, keys) - mean(b, keys); out = []
    av = [a[k] for k in keys]; bv = [b[k] for k in keys]
    al = [len(v) for v in av]; bl = [len(v) for v in bv]; nk = len(keys)
    ka = [n.bit_length() for n in al]; kb = [n.bit_length() for n in bl]; kk = nk.bit_length(); gb = rng.getrandbits
    for _ in range(n_boot):
        idx = []
        for _i in range(nk):
            r = gb(kk)
            while r >= nk: r = gb(kk)
            idx.append(r)
        sa = na = sb = nb = 0
        for j in idx:
            v = av[j]; lv = al[j]; kj = ka[j]; na += lv
            for _j in range(lv):
                x = gb(kj)
                while x >= lv: x = gb(kj)
                sa += v[x]
        for j in idx:
            v = bv[j]; lv = bl[j]; kj = kb[j]; nb += lv
            for _j in range(lv):
                x = gb(kj)
                while x >= lv: x = gb(kj)
                sb += v[x]
        out.append(sa / na - sb / nb)
    out.sort()
    res = (point, out[int(0.025 * n_boot)], out[int(0.975 * n_boot) - 1], len(keys))
    _PAIRED_CACHE[ck] = res
    return res


def _paired_boot_pair(pair):
    a, b = pair
    return paired_boot(a, b)


def paired_boot_many(pairs):
    """Run independent paired_boot calls across processes; results are identical to calling paired_boot in order."""
    if len(pairs) < 2:
        return [paired_boot(a, b) for a, b in pairs]
    import concurrent.futures, os
    workers = min(8, os.cpu_count() or 1, len(pairs))
    if workers < 2:
        return [paired_boot(a, b) for a, b in pairs]
    try:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(_paired_boot_pair, pairs))
    except (OSError, PermissionError, concurrent.futures.process.BrokenProcessPool):
        return [paired_boot(a, b) for a, b in pairs]


def p90(xs):
    """90th percentile, linear interpolation between order statistics (statistics.quantiles 'inclusive')."""
    return statistics.quantiles(xs, n=10, method="inclusive")[8] if len(xs) > 1 else xs[0]
