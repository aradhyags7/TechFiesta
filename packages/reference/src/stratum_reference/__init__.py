"""Independent tiny-instance oracle. Input rows belong to one validated snapshot."""
from dataclasses import dataclass
from itertools import product
from math import prod, isfinite


@dataclass(frozen=True)
class Event:
    key: str
    src: str
    dst: str
    amount: int
    time: int
    currency: str = "INR"
    sequence: int | None = None


@dataclass(frozen=True)
class Result:
    status: str
    objective: int | None = None
    witness: tuple[int, ...] | None = None
    upper_bound: float | int | None = None
    time_limit_s: float | None = None


def enumerate_paths(rows, seeds, depth, gap, horizon, max_paths=1000):
    """Scan raw events, independent of Rust indices. Use one integer time unit."""
    by_id = {e.key: e for e in rows}
    if len(by_id) != len(rows) or any(
        type(e.amount) is not int or not 1 <= e.amount < 2**53
        or type(e.time) is not int for e in rows
    ):
        raise ValueError("invalid or duplicate event")
    if (not seeds or len(set(seeds)) != len(seeds) or set(seeds) - by_id.keys()
            or len({by_id[k].currency for k in seeds}) != 1):
        raise ValueError("invalid seed partition")
    if depth < 2 or gap <= 0 or horizon < 0:
        raise ValueError("invalid limits")
    paths = {}
    layer = [(k,) for k in seeds]
    while layer:
        following = []
        for path in layer:
            if len(path) > 1 and path[-1] in seeds:
                continue
            last = by_id[path[-1]]
            for e in rows:
                delay = e.time - last.time
                elapsed = e.time - by_id[path[0]].time
                if (last.dst != e.src or last.currency != e.currency
                        or not 0 <= delay <= gap or elapsed > horizon):
                    continue
                if delay == 0 and (last.sequence is None or e.sequence is None
                                   or last.sequence >= e.sequence):
                    continue
                if len(paths) >= max_paths:
                    raise OverflowError("path limit")
                full = path + (e.key,)
                window = gap * len(path)
                paths[full] = (20000 * (window - elapsed) + window) // (2 * window)
                if len(full) < depth:
                    following.append(full)
        layer = following
    return {e.key: e.amount for e in rows}, paths


def verify(cap, paths, vector):
    used = dict.fromkeys(cap, 0)
    score = 0
    for (path, reward), amount in zip(paths.items(), vector, strict=True):
        if type(amount) is not int or amount < 0:
            raise ValueError("invalid allocation")
        score += reward * amount
        for key in path:
            used[key] += amount
            if used[key] > cap[key]:
                raise ValueError("capacity exceeded")
    return score


def bounds(cap, paths):
    return [min(cap[k] for k in path) for path in paths]


def exhaustive(cap, paths, limit=1_000_000):
    sizes = [n + 1 for n in bounds(cap, paths)]
    if prod(sizes) > limit:
        return Result("size_limit")
    best = Result("optimal", 0, (0,) * len(paths))
    for vector in product(*(range(n) for n in sizes)):
        try:
            score = verify(cap, paths, vector)
        except ValueError:
            continue
        if score > best.objective:
            best = Result("optimal", score, vector)
    return Result(best.status, best.objective, best.witness, best.objective)


def highs(cap, paths, seconds=10):
    import highspy as h

    if not isfinite(seconds) or seconds < 0:
        raise ValueError("invalid time limit")
    if not paths:
        return Result("optimal", 0, (), 0, seconds)
    upper = bounds(cap, paths)
    if sum(upper) * 10000 >= 2**53:
        raise OverflowError("outside tiny integer solver range")
    model = h.Highs()
    model.silent()
    model.setOptionValue("time_limit", float(seconds))
    model.setOptionValue("mip_rel_gap", 0.0)
    model.setOptionValue("mip_abs_gap", 0.0)
    variables = [model.addIntegral(lb=0, ub=n) for n in upper]
    for key, capacity in cap.items():
        terms = [x for x, path in zip(variables, paths) if key in path]
        if terms:
            model.addConstr(sum(terms) <= capacity)
    model.maximize(sum(x * q for x, q in zip(variables, paths.values())))
    status = model.getModelStatus()
    states = h.HighsModelStatus
    label = {states.kOptimal: "optimal", states.kTimeLimit: "timeout",
             states.kInfeasible: "infeasible", states.kUnbounded: "unbounded",
             states.kUnknown: "unknown"}.get(status, "error")
    solution = model.getSolution()
    info = model.getInfo()
    upper_bound = (info.mip_dual_bound if info.valid and isfinite(info.mip_dual_bound)
                   and label in ("optimal", "timeout", "unknown") and info.mip_dual_bound >= 0
                   else None)
    if not solution.value_valid or label not in ("optimal", "timeout", "unknown"):
        return Result(label if label != "optimal" else "error",
                      upper_bound=upper_bound, time_limit_s=seconds)
    values = solution.col_value
    if any(abs(x - round(x)) > 1e-6 for x in values):
        return Result("error")
    vector = tuple(round(x) for x in values)
    objective = verify(cap, paths, vector)
    if upper_bound is not None and upper_bound < objective - 1e-6:
        return Result("error", time_limit_s=seconds)
    return Result(label, objective, vector, objective if label == "optimal" else upper_bound,
                  seconds)
