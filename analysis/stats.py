"""Hierarchical bootstrap and small helpers. Standard library only."""
import random
import statistics

N_BOOT = 10_000


_HIER_CACHE = {}
_PAIRED_CACHE = {}


def _hier_key(cells, n_boot=N_BOOT, seed=0):
    return (n_boot, seed, tuple((k, tuple(v)) for k, v in sorted(cells.items())))


def hier_boot(cells, n_boot=N_BOOT, seed=0):
    """cells: {problem: [0/1, ...]}. Resample problems, then attempts within each drawn problem.
    Returns (point, lo, hi) for the pooled pass rate, 95% percentile interval."""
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
    res = (point, out[int(0.025 * n_boot)], out[int(0.975 * n_boot) - 1])
    _HIER_CACHE[ck] = res
    return res


def _paired_key(a, b, n_boot=N_BOOT, seed=0):
    keys = sorted(set(a) & set(b))
    return (n_boot, seed, tuple((k, tuple(a[k])) for k in keys), tuple((k, tuple(b[k])) for k in keys))


def paired_boot(a, b, n_boot=N_BOOT, seed=0):
    """Difference in pass rate a - b on the problems both have. The same problems are drawn for both configs in each
    resample; attempts are resampled within each config. Returns (point, lo, hi, n_problems)."""
    ck = _paired_key(a, b, n_boot, seed)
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


def _hier_boot_one(cells):
    return hier_boot(cells)


def hier_boot_many(cells_list):
    """Compute independent hier_boot calls across processes, filling the cache; results match calling hier_boot in order."""
    pending = {}
    for cells in cells_list:
        if not cells:
            continue
        ck = _hier_key(cells)
        if ck not in _HIER_CACHE and ck not in pending:
            pending[ck] = dict(cells)
    if not pending:
        return
    items = list(pending.items())
    import concurrent.futures, os
    workers = min(8, os.cpu_count() or 1, len(items))
    results = None
    if workers >= 2:
        try:
            with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(_hier_boot_one, (cells for _, cells in items)))
        except (OSError, PermissionError, concurrent.futures.process.BrokenProcessPool):
            results = None
    if results is None:
        results = [hier_boot(cells) for _, cells in items]
    for (ck, _), res in zip(items, results):
        _HIER_CACHE[ck] = res


def paired_boot_many(pairs):
    """Run independent paired_boot calls across processes; results are identical to calling paired_boot in order."""
    if len(pairs) < 2:
        return [paired_boot(a, b) for a, b in pairs]
    pending = {}
    keys = []
    for a, b in pairs:
        ck = _paired_key(a, b)
        keys.append(ck)
        if ck not in _PAIRED_CACHE and ck not in pending:
            pending[ck] = (a, b)
    if not pending:
        return [_PAIRED_CACHE[ck] for ck in keys]
    items = list(pending.items())
    import concurrent.futures, os
    workers = min(8, os.cpu_count() or 1, len(items))
    results = None
    if workers >= 2:
        try:
            with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(_paired_boot_pair, (pair for _, pair in items)))
        except (OSError, PermissionError, concurrent.futures.process.BrokenProcessPool):
            results = None
    if results is None:
        results = [paired_boot(a, b) for _, (a, b) in items]
    else:
        for (ck, _), res in zip(items, results):
            _PAIRED_CACHE[ck] = res
    return [_PAIRED_CACHE[ck] if ck in _PAIRED_CACHE else paired_boot(*pair) for ck, pair in zip(keys, pairs)]


def p90(xs):
    """90th percentile, linear interpolation between order statistics (statistics.quantiles 'inclusive')."""
    return statistics.quantiles(xs, n=10, method="inclusive")[8] if len(xs) > 1 else xs[0]
