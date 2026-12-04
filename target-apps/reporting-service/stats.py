"""Statistiques par colonne et agrégations (bibliothèque standard uniquement)."""
import math
import statistics
from collections import Counter, defaultdict

from common.errors import ApiError

FUNCS = ("count", "sum", "mean", "min", "max")


def to_number(value: str) -> float | None:
    value = value.strip()
    if not value or "_" in value:
        return None
    for candidate in (value, value.replace(",", ".")):
        try:
            number = float(candidate)
        except ValueError:
            continue
        if math.isfinite(number):
            return number
    return None


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def column_stats(columns: list[str], rows: list[list[str]]) -> list[dict]:
    result = []
    for idx, name in enumerate(columns):
        values = [r[idx].strip() for r in rows]
        non_empty = [v for v in values if v]
        info = {"name": name, "count": len(non_empty), "missing": len(values) - len(non_empty)}
        numbers = [to_number(v) for v in non_empty]
        if not non_empty:
            info["type"] = "empty"
        elif all(n is not None for n in numbers):
            info.update(
                type="numeric", min=_r(min(numbers)), max=_r(max(numbers)), sum=_r(sum(numbers)),
                mean=_r(statistics.fmean(numbers)), median=_r(statistics.median(numbers)),
                stdev=_r(statistics.stdev(numbers)) if len(numbers) > 1 else None)
        else:
            counter = Counter(non_empty)
            info.update(type="text", unique=len(counter),
                        top_values=[{"value": v, "count": n} for v, n in counter.most_common(5)])
        result.append(info)
    return result


def aggregate(columns, rows, group_by: str, func: str, metric: str | None = None) -> dict:
    if group_by not in columns:
        raise ApiError(400, "invalid_parameter", f"group_by inconnu : {group_by!r}")
    if func not in FUNCS:
        raise ApiError(400, "invalid_parameter", f"func : {', '.join(FUNCS)}")
    if func != "count":
        if metric is None or metric not in columns:
            raise ApiError(400, "invalid_parameter", "metric (colonne existante) requis pour cette fonction.")
    gi = columns.index(group_by)
    mi = columns.index(metric) if metric else None

    groups: dict[str, list[float]] = defaultdict(list)
    counts: Counter = Counter()
    for row in rows:
        key = row[gi].strip() or "(vide)"
        counts[key] += 1
        if mi is not None:
            number = to_number(row[mi])
            if number is not None:
                groups[key].append(number)

    out = []
    for key in sorted(counts):
        if func == "count":
            value = counts[key]
        elif not groups[key]:
            continue
        else:
            nums = groups[key]
            value = _r({"sum": sum, "min": min, "max": max, "mean": statistics.fmean}[func](nums))
        out.append({"key": key, "value": value})
    return {"group_by": group_by, "metric": metric, "func": func,
            "total_groups": len(out), "groups": out[:1000]}
