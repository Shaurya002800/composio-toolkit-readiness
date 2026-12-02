#!/usr/bin/env python3
"""Collect public documentation signals and combine them with editorial review."""
import argparse
import csv
import html
import json
import re
import ssl
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlsplit
from urllib.error import URLError
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PATTERNS = {
    "OAuth2": r"oauth[ ._-]*2|oauth 2\.0",
    "API key": r"api[ _-]+keys?",
    "Token": r"bearer token|access tokens?|personal access token",
    "Basic": r"basic auth(?:entication)?",
    "JWT": r"json web token|\bJWT\b",
    "GraphQL": r"\bgraphql\b",
    "REST": r"\bREST\b",
    "Sandbox": r"\bsandbox\b|\btestnet\b|developer (?:org|workspace)",
    "Plan": r"paid plan|enterprise plan|subscription|pricing tier",
    "Approval": r"app review|production access|approval|admin permission",
    "MCP": r"model context protocol|\bMCP server\b",
    "CLI": r"command.line|\bCLI\b",
}
FIELDS = ("id", "description", "auth", "access", "surface", "verdict", "blocker", "source")


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, text):
        if self.hidden == 0:
            self.parts.append(text)


def tls_context():
    context = ssl.create_default_context()
    system_bundle = Path("/etc/ssl/cert.pem")
    if ssl.get_default_verify_paths().cafile is None and system_bundle.is_file():
        context.load_verify_locations(cafile=str(system_bundle))
    return context


def fetch(item, context):
    url = item["requested"]
    try:
        request = Request(url, headers={"User-Agent": "ToolkitReadinessResearch/1.0 (public docs)"})
        if urlsplit(url).scheme != "https":
            raise ValueError("Expected HTTPS documentation")
        with urlopen(request, timeout=12, context=context) as response:
            content = response.read(750_000).decode("utf-8", errors="replace")
            resolved = response.url
            content_type = response.headers.get_content_type()
        if content_type == "text/html":
            parser = VisibleText()
            parser.feed(content)
            content = " ".join(parser.parts)
        signals = signals_for(html.unescape(content))
        return dict(item, resolved=resolved, status="retrieved" if content.strip() else "empty",
                    signals=signals)
    except (OSError, URLError, ValueError) as error:
        return dict(item, resolved=url, status=type(error).__name__, signals=[])


def signals_for(content):
    return [name for name, pattern in PATTERNS.items()
            if re.search(pattern, content, re.IGNORECASE)]


def load_json(path):
    return path.read_text().strip() and json.loads(path.read_text())


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def assemble(apps, hypotheses, evidence, review):
    capture_by_id = {}
    for source in evidence:
        capture_by_id.setdefault(source["id"], []).append(source)
    records = []
    for app in apps:
        key = app["id"]
        initial = dict(hypotheses[key])
        initial["source"] = "https://" + initial["source"]
        edited = review.get(str(key), {})
        captures = capture_by_id.get(key, [])
        good_sources = [source for source in captures if source["status"] == "retrieved"]
        matches = sorted({term for source in good_sources for term in source["signals"]})
        final = dict(initial, **edited)
        final.setdefault("mcp", "Not established in this source set")
        final["first_pass"] = {**initial, "mcp": "Not established in this source set"}
        final["auth"] = final["auth"].split(",")
        final["sources"] = captures
        final["signals"] = matches
        if not good_sources:
            final["evidence_status"] = "Needs source review"
        elif edited:
            final["evidence_status"] = "Targeted review"
        else:
            final["evidence_status"] = "Documentation retrieved"
        final["auth_signal"] = any(auth in matches for auth in final["auth"])
        final["document_signals"] = {
            "auth_candidates": [term for term in matches if term in {"OAuth2", "API key", "Token", "Basic", "JWT"}],
            "interface_candidates": [term for term in matches if term in {"REST", "GraphQL", "CLI", "MCP"}],
            "access_candidates": [term for term in matches if term in {"Sandbox", "Plan", "Approval"}],
        }
        records.append(dict(app, **{k: v for k, v in final.items() if k != "id"}))
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Refresh source signals over HTTP")
    parser.add_argument("--ids", nargs="+", type=int, help="Limit to assignment IDs")
    parser.add_argument("--out", type=Path, default=ROOT / "build")
    options = parser.parse_args()
    apps = load_json(DATA / "apps.json")
    if options.ids:
        apps = [app for app in apps if app["id"] in options.ids]
        if {app["id"] for app in apps} != set(options.ids):
            parser.error("IDs must be between 1 and 100")
    ids = {app["id"] for app in apps}
    with (DATA / "research.psv").open() as file:
        hypotheses = {int(row["id"]): row for row in csv.DictReader(file, fieldnames=FIELDS, delimiter="|")}
    saved = [v for v in load_json(DATA / "observations.json") if v["id"] in ids]
    if options.live:
        context = tls_context()
        with ThreadPoolExecutor(max_workers=8) as pool:
            refreshed = list(pool.map(lambda item: fetch(item, context), saved))
        write_json(options.out / "live-observations.json", refreshed)
        saved = refreshed
    final = assemble(apps, hypotheses, saved, load_json(DATA / "review.json"))
    catalog = {entry["id"]: entry["matches"] for entry in load_json(DATA / "catalog.json")}
    for row in final:
        row["composio_matches"] = catalog.get(row["id"], [])
    write_json(options.out / "results.json", final)
    write_json(options.out / "review-queue.json", [
        {"id": row["id"], "app": row["app"], "signals": row["document_signals"],
         "recheck": [label for label, needed in (
             ("source retrieval", not any(source["status"] == "retrieved" for source in row["sources"])),
             ("auth evidence", not row["auth_signal"] and row["auth"] != ["None"]),
             ("access", row["access"] == "Unknown"),
             ("MCP identity", "MCP" in row["signals"] and row["mcp"].startswith("Not established")),
         ) if needed]} for row in final
    ])
    with (options.out / "results.csv").open("w", newline="") as handle:
        columns = ["id", "app", "category", "description", "auth", "access", "surface",
                   "mcp", "verdict", "blocker", "evidence_status", "sources"]
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in final:
            writer.writerow(dict(row, auth=", ".join(row["auth"]),
                                 sources=" ".join(s["resolved"] for s in row["sources"])))
    print(json.dumps({
        "apps": len(final),
        "verdicts": dict(Counter(row["verdict"] for row in final)),
        "evidence": dict(Counter(row["evidence_status"] for row in final)),
        "source_fetches": dict(Counter(row["status"] for row in saved)),
    }))


if __name__ == "__main__":
    main()
