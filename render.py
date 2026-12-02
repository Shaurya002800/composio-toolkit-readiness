#!/usr/bin/env python3
"""Render the reviewer's self-contained HTML case study from the pipeline output."""
import argparse
import html
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def esc(value):
    return html.escape(str(value), quote=True)


def link(url, name):
    return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(name)}</a>'


def render_record(row):
    evidence = "".join(
        f'<li>{link(s["resolved"], s["resolved"].split("/")[2])} · {esc(s["status"])}</li>'
        for s in row["sources"]
    )
    catalog_matches = ", ".join(match["label"] for match in row["composio_matches"])
    catalog_hint = f'<small>Composio catalog · {esc(catalog_matches)}</small>' if catalog_matches else ""
    return (
        f'<tr data-category="{esc(row["category"])}" data-verdict="{esc(row["verdict"])}">'
        f'<th scope="row">{esc(row["app"])}<small>{esc(row["description"])}</small></th>'
        f'<td>{esc(row["category"])}</td><td>{esc(", ".join(row["auth"]))}</td>'
        f'<td>{esc(row["access"])}</td><td>{esc(row["surface"])}'
        f'<small>MCP · {esc(row["mcp"])}</small>{catalog_hint}</td>'
        f'<td><strong class="badge {esc(row["verdict"].lower())}">{esc(row["verdict"])}</strong>'
        f'<small>{esc(row["blocker"])}</small></td>'
        f'<td><details><summary>{esc(row["evidence_status"])}</summary><ul>{evidence}</ul>'
        f'<small>Keyword signals · {esc(", ".join(row["signals"]) or "None captured")}</small>'
        f'</details></td></tr>'
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", help="Reviewer-accessible source URL to show on the page")
    options = parser.parse_args()
    rows = json.loads((ROOT / "build/results.json").read_text())
    by_id = {r["id"]: r for r in rows}
    audit = json.loads((ROOT / "data/audit.json").read_text())
    categories = list(dict.fromkeys(r["category"] for r in rows))
    counts = Counter(r["verdict"] for r in rows)
    auth = Counter(a for r in rows for a in r["auth"] if a not in {"Unknown", "None"})
    leading_auth, auth_count = auth.most_common(1)[0]
    easy_access = {"Trial", "Free", "Local"}
    access_counts = Counter(r["access"] for r in rows)
    hard_counts = Counter({k: v for k, v in access_counts.items() if k not in easy_access | {"Unknown"}})
    gate, gate_count = hard_counts.most_common(1)[0]
    retrieved = sum(any(s["status"] == "retrieved" for s in r["sources"]) for r in rows)
    researched_categories = [(sum(r["access"] in easy_access for r in rows if r["category"] == c), c) for c in categories]
    best_n, best_c = max(researched_categories)
    scores = Counter()
    audit_rows = []
    for item in audit:
        row = by_id[item["id"]]
        field = item["field"]
        baseline, revised = row["first_pass"][field], row[field]
        revised = ",".join(revised) if isinstance(revised, list) else revised
        before_ok, after_ok = baseline == item["expected"], revised == item["expected"]
        scores.update({"before": int(before_ok), "after": int(after_ok)})
        audit_rows.append(
            f'<tr><th scope="row">{esc(row["app"])}</th><td>{esc(field)}</td>'
            f'<td>{esc(baseline)}<small>{"Match" if before_ok else ("Unconfirmed" if field == "mcp" else "Miss")}</small></td>'
            f'<td>{esc(revised)}<small>{"Match" if after_ok else "Miss"}</small></td>'
            f'<td>{esc(item["note"])} · {link(item["source"], "Source")}</td></tr>'
        )
    bars = "".join(
        f'<div class="bar-row"><span>{esc(c)}</span>'
        f'<div class="bar" aria-hidden="true"><i style="width:{n*10}%"></i></div><strong>{n}/10</strong></div>'
        for n, c in researched_categories
    )
    options_html = "".join(f'<option>{esc(c)}</option>' for c in categories)
    verdict_options = "".join(f'<option>{esc(v)}</option>' for v in ["Pilot","Conditional","Outreach","Research"])
    source = link(options.repo, "Source repository and README") if options.repo else "Source and README are included with the project files."
    replacements = {
        "TOTAL": len(rows), "CATALOG": sum(bool(r["composio_matches"]) for r in rows), "PILOT": counts["Pilot"], "CONDITIONAL": counts["Conditional"],
        "OUTREACH": counts["Outreach"], "RESEARCH": counts["Research"], "RETRIEVED": retrieved,
        "AUTH": f"{esc(leading_auth)} appears in {auth_count} app profiles",
        "ACCESS": f"{esc(best_c)} leads with {best_n} pilot access paths out of 10",
        "GATE": f"{esc(gate)} is the most frequent known gate ({gate_count} apps)",
        "UNKNOWN": access_counts["Unknown"], "BEFORE": scores["before"],
        "AFTER": scores["after"], "AUDIT_SIZE": len(audit), "BARS": bars,
        "CATEGORY_OPTIONS": options_html, "VERDICT_OPTIONS": verdict_options,
        "ROWS": "".join(render_record(r) for r in rows), "AUDIT": "".join(audit_rows),
        "SOURCE": source, "DATA": json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c"),
    }
    output = (ROOT / "template.html").read_text()
    for key, value in replacements.items():
        output = output.replace("{{" + key + "}}", str(value))
    (ROOT / "dist").mkdir(exist_ok=True)
    (ROOT / "dist/index.html").write_text(output)


if __name__ == "__main__":
    main()
