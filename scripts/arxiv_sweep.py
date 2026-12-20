"""
Reproducible arXiv novelty sweep for the MCP-QoS paper.

Replays a fixed set of keyword queries against the arXiv API over a date
window and writes every hit to results/literature/arxiv_sweep.csv (deduplicated by
arXiv id). Run this before submission so the related-work sweep has a
documented, re-runnable trail ("re-run sweep right before submission").

    Rows are **merged** into an existing results/literature/arxiv_sweep.csv (deduplicated by arXiv id per
    query), so re-running the sweep never discards previously recorded hits — it only adds new
    ones. 

    python scripts/arxiv_sweep.py                 # default window: since 2024-01-01
    python scripts/arxiv_sweep.py --since 2026-01-01 --max 30
    python scripts/arxiv_sweep.py --dry-run       # print the queries, fetch nothing

Uses only the Python stdlib (urllib + xml.etree) so it runs in any env.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import sys
import time
import xml.etree.ElementTree as ET
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://export.arxiv.org/api/query"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "arxiv_sweep.csv")

ATOM = "{http://www.w3.org/2005/Atom}"

# One entry per claim-adjacent facet of the paper. Each query is a single
# arXiv `search_query`; keep them phrase-quoted so the scope is reproducible.
QUERIES: list[tuple[str, str]] = [
    (
        "mcp_tool_serving_qos",
        'all:"Model Context Protocol" AND (all:"QoS" OR all:"scheduling" '
        'OR all:"admission" OR all:"proxy" OR all:"gateway" OR all:"rate limit")',
    ),
    (
        "mcp_gateway_proxy",
        'all:"Model Context Protocol" AND (all:"gateway" OR all:"proxy" OR all:"proxy layer")',
    ),
    (
        "agent_admission_control",
        'all:"admission control" AND (all:"LLM" OR all:"agent" OR all:"tool") AND '
        'cat:cs.*',
    ),
    (
        "agents_rate_limited_backends",
        '(all:"rate limit" OR all:"rate-limited") AND (all:"agent" OR all:"LLM") AND '
        '(all:"backend" OR all:"API" OR all:"tool call") AND cat:cs.*',
    ),
    (
        "capacity_identification_probing",
        'all:"capacity" AND (all:"probing" OR all:"probe" OR all:"identif") AND '
        '(all:"backend" OR all:"service" OR all:"concurrency" OR all:"admission") AND cat:cs.*',
    ),
    (
        "tool_call_scheduling_slo",
        '(all:"tool call" OR all:"tool invocation" OR all:"tool-use") AND '
        '(all:"scheduling" OR all:"priority" OR all:"SLO" OR all:"QoS") AND cat:cs.*',
    ),
    (
        "slo_admission_serving",
        '(all:"SLO" OR all:"service level objective") AND (all:"admission control" '
        'OR all:"scheduling") AND (all:"LLM" OR all:"inference" OR all:"serving") AND cat:cs.*',
    ),
    (
        "multiclass_queueing_mva",
        '(all:"queueing network" OR all:"MVA" OR all:"mean value analysis") AND '
        '(all:"LLM" OR all:"agent" OR all:"GPU" OR all:"workload") AND cat:cs.*',
    ),
    (
        "agent_congestion_control",
        '(all:"congestion control" OR all:"AIMD") AND (all:"agent" OR all:"LLM") AND cat:cs.*',
    ),
    (
        "gateway_admission_draft",
        '(all:"gateway" AND (all:"admission control" OR all:"congestion")) AND cat:cs.*',
    ),
]


def _fetch(search_query: str, start: int, max_results: int, retries: int = 5) -> str:
    params = {
        "search_query": search_query,
        "start": start,
        "max_results": max_results,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    url = f"{API}?{urlencode(params)}"
    for attempt in range(retries):
        try:
            req = Request(url, headers={"User-Agent": "mcp-qos-novelty-sweep/1.0"})
            with urlopen(req, timeout=45) as r:
                return r.read().decode("utf-8", errors="replace")
        except HTTPError as exc:
            if (exc.code == 429 or exc.code >= 500) and attempt < retries - 1:
                wait = 8 * (attempt + 1)
                print(f"  HTTP {exc.code}; backing off {wait}s", file=sys.stderr)
                time.sleep(wait)
                continue
            if attempt == retries - 1:
                raise
        except (URLError, OSError) as exc:  # transient network errors
            if attempt == retries - 1:
                raise
            print(f"  transient error ({exc}); retrying", file=sys.stderr)
            time.sleep(3 * (attempt + 1))


def _entries(atom: str) -> list[dict]:
    root = ET.fromstring(atom)
    out = []
    for entry in root.findall(f"{ATOM}entry"):
        out.append(
            {
                "id": entry.find(f"{ATOM}id").text.rsplit("/", 1)[-1],
                "title": " ".join((entry.findtext(f"{ATOM}title") or "").split()),
                "published": (entry.findtext(f"{ATOM}published") or "")[:10],
                "authors": ", ".join(
                    a.findtext(f"{ATOM}name") or ""
                    for a in entry.findall(f"{ATOM}author")
                ),
                "categories": " ".join(
                    c.get("term") or "" for c in entry.findall(f"{ATOM}category")
                ),
                "url": entry.find(f"{ATOM}id").text,
                "summary": " ".join(
                    (entry.findtext(f"{ATOM}summary") or "").split()
                ),
            }
        )
    return out


def _load_existing(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def run(queries: list[tuple[str, str]], since: dt.date, max_per: int,
        dry: bool = False) -> None:
    rows = _load_existing(OUT)
    seen = {(r["id"], r["query"]) for r in rows}
    print(f"arXiv sweep window: [{since.isoformat()} .. today]  (max {max_per}/query)"
          f"  [{len(rows)} rows already on record]")
    for name, query in queries:
        q = f"({query}) AND submittedDate:[{since.strftime('%Y%m%d')}0000 TO 999912312359]"
        if dry:
            print(f"[{name}] {q}")
            continue
        batch, start = [], 0
        while start < max_per:
            hits = _entries(_fetch(q, start, min(100, max_per - start)))
            if not hits:
                break
            batch.extend(hits)
            start += len(hits)
            if len(hits) < 100:
                break
            time.sleep(3.0)  # arXiv API etiquette
        fresh = [h for h in batch if (h["id"], name) not in seen]
        for h in fresh:
            seen.add((h["id"], name))
            rows.append({**h, "query": name})
        print(f"[{name}] {len(batch)} hits ({len(fresh)} new)")
        time.sleep(3.0)
    if dry:
        return
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["query", "id", "published", "title", "authors", "url", "summary"]
        )
        writer.writeheader()
        for r in rows:
            r.pop("categories", None)
            writer.writerow(r)
    print(f"\n{len(rows)} unique hits -> {OUT}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", type=dt.date.fromisoformat, default=dt.date(2024, 1, 1),
                    help="earliest submission date (default 2024-01-01)")
    ap.add_argument("--max", type=int, default=40, help="max hits per query (default 40)")
    ap.add_argument("--dry-run", action="store_true", help="print queries, fetch nothing")
    args = ap.parse_args()
    run(QUERIES, args.since, args.max, dry=args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
