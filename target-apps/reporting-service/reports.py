"""Construction et rendu des rapports."""
from common.http import iso_now
from stats import aggregate, column_stats


def build_report(report_id: str, title: str, dataset: dict, columns, rows) -> dict:
    cols = column_stats(columns, rows)
    cells = len(rows) * len(columns)
    missing = sum(c["missing"] for c in cols)
    numeric = [c["name"] for c in cols if c["type"] == "numeric"]
    text = [c for c in cols if c["type"] == "text"]

    breakdowns = []
    if numeric:
        for c in [t for t in text if 2 <= t["unique"] <= 20][:2]:
            breakdowns.append(aggregate(columns, rows, c["name"], "sum", numeric[0]))
    return {
        "id": report_id, "title": title, "generated_at": iso_now(),
        "dataset": {k: dataset[k] for k in ("id", "name", "original_filename", "n_rows", "n_columns")},
        "summary": {
            "rows": len(rows), "columns": len(columns), "numeric_columns": numeric,
            "text_columns": [t["name"] for t in text], "missing_cells": missing,
            "completeness_pct": round(100 * (1 - missing / cells), 2) if cells else 100.0,
        },
        "columns": cols, "breakdowns": breakdowns,
    }


def render_markdown(report: dict) -> str:
    s, d = report["summary"], report["dataset"]
    lines = [f"# {report['title']}", "",
             f"Généré le {report['generated_at']} — jeu de données « {d['name']} » ({d['original_filename']})", "",
             "## Résumé", "",
             f"- Lignes : {s['rows']}", f"- Colonnes : {s['columns']}",
             f"- Cellules manquantes : {s['missing_cells']} (complétude {s['completeness_pct']} %)", "",
             "## Colonnes", ""]
    for c in report["columns"]:
        if c["type"] == "numeric":
            lines.append(f"- **{c['name']}** (numérique) : min {c['min']}, max {c['max']}, "
                         f"moyenne {c['mean']}, médiane {c['median']}, somme {c['sum']}")
        elif c["type"] == "text":
            top = ", ".join(f"{t['value']} ({t['count']})" for t in c["top_values"])
            lines.append(f"- **{c['name']}** (texte) : {c['unique']} valeurs distinctes ; fréquentes : {top}")
        else:
            lines.append(f"- **{c['name']}** : vide")
    for b in report["breakdowns"]:
        lines += ["", f"## {b['metric']} par {b['group_by']} ({b['func']})", ""]
        lines += [f"- {g['key']} : {g['value']}" for g in b["groups"]]
    return "\n".join(lines) + "\n"
