#!/usr/bin/env python3
"""Discover public documentation signals using app names and starting URLs only."""
import argparse
import csv
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.request import Request, urlopen

from research import DATA, FIELDS, ROOT, signals_for, tls_context, write_json

LINK_TERMS = re.compile(r"authenticat|authoriz|oauth|api[-_ /]key|sandbox|api[-_ /]reference|mcp", re.I)
GROUPS = {
    "auth": {"OAuth2", "API key", "Token", "Basic", "JWT"},
    "interface": {"GraphQL", "REST", "CLI", "MCP"},
    "access": {"Sandbox", "Plan", "Approval"},
}


class Document(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.text = []
        self.links = []
        self.anchor = None
        self.anchor_text = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        if tag == "a":
            self.anchor = dict(attrs).get("href")
            self.anchor_text = []

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        if tag == "a" and self.anchor:
            self.links.append((self.anchor, " ".join(self.anchor_text)))
            self.anchor = None

    def handle_data(self, text):
        if self.hidden == 0:
            self.text.append(text)
            if self.anchor:
                self.anchor_text.append(text)


def read_page(url, context):
    if urlsplit(url).scheme != "https":
        raise ValueError("Starting URLs must use HTTPS")
    try:
        request = Request(url, headers={"User-Agent": "ToolkitReadinessResearch/2.0 (public documentation)"})
        with urlopen(request, timeout=8, context=context) as response:
            raw = response.read(750_000).decode("utf-8", errors="replace")
            resolved = response.url
            content_type = response.headers.get_content_type()
        document = Document()
        if content_type == "text/html":
            document.feed(raw)
            content = " ".join(document.text)
        else:
            content = raw if content_type.startswith("text/") else ""
        status = "readable" if len(content.strip()) >= 170 else "sparse"
        return {"url": resolved, "status": status,
                "signals": signals_for(content) if status == "readable" else [],
                "links": document.links}
    except HTTPError as error:
        status = f"HTTP {error.code}"
    except (OSError, URLError) as error:
        status = type(error).__name__
    return {"url": url, "status": status, "signals": [], "links": []}


def choose_followup(page):
    origin = urlsplit(page["url"])
    candidates = {}
    for href, label in page["links"]:
        url = urldefrag(urljoin(page["url"], href)).url
        target = urlsplit(url)
        if (target.scheme != "https" or target.netloc != origin.netloc or
                target.query or url == page["url"] or target.path.endswith(".pdf")):
            continue
        relevance = len(LINK_TERMS.findall(label)) * 2 + len(LINK_TERMS.findall(target.path))
        if relevance:
            candidates[url] = max(relevance, candidates.get(url, 0))
    return max(candidates, key=candidates.get) if candidates else None


def discover(app, context, follow):
    first = read_page(app["docs_url"], context)
    next_url = choose_followup(first) if follow else None
    pages = [first] + ([read_page(next_url, context)] if next_url else [])
    claims = {}
    for field, allowed in GROUPS.items():
        supporting = {}
        for page in pages:
            for signal in allowed.intersection(page["signals"]):
                supporting.setdefault(signal, []).append(page["url"])
        claims[field] = dict(sorted(supporting.items()))
    for page in pages:
        del page["links"]
    return {"id": app["id"], "app": app["app"], "seed": app["docs_url"],
            "pages": pages, "candidates": claims,
            "requires_review": ["plan eligibility", "production permission", "toolkit verdict"]}


def get_apps(manifest):
    if manifest:
        return json.loads(manifest.read_text())
    apps = json.loads((DATA / "apps.json").read_text())
    with (DATA / "research.psv").open() as file:
        starting_urls = {int(r["id"]): "https://" + r["source"]
                         for r in csv.DictReader(file, fieldnames=FIELDS, delimiter="|")}
    return [dict(app, docs_url=starting_urls[app["id"]]) for app in apps]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="JSON array with id, app and docs_url")
    parser.add_argument("--ids", type=int, nargs="+")
    parser.add_argument("--out", type=Path, default=ROOT / "build/discovery.json")
    parser.add_argument("--seed-only", action="store_true", help="Skip discovery of a second docs page")
    options = parser.parse_args()
    apps = get_apps(options.manifest)
    if options.ids:
        apps = [app for app in apps if app["id"] in options.ids]
        if {app["id"] for app in apps} != set(options.ids):
            parser.error("An ID was not found in the manifest")
    context = tls_context()
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(lambda app: discover(app, context, not options.seed_only), apps))
    write_json(options.out, rows)
    print(json.dumps({
        "apps": len(rows),
        "apps_with_readable_source": sum(any(p["status"] == "readable" for p in row["pages"]) for row in rows),
        "followup_pages": sum(len(row["pages"]) - 1 for row in rows),
        "page_status": dict(Counter(p["status"] for row in rows for p in row["pages"])),
    }))


if __name__ == "__main__":
    main()
