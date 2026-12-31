# -*- coding: utf-8 -*-
"""轻量文献反幻觉核验与前沿检索工具（纯标准库，无需 API key）。

用法（任意 Python 3.9+）：
  # 1) 核验一批 DOI 是否真实存在、标题与年份是否和 AI 声称的一致
  python -X utf8 -B tools/verify_doi.py verify-doi 10.1002/adma.202413523 10.9999/fake-0000

  # 2) 按机制关键词检索近 N 年前沿文献（走 OpenAlex；若 arXiv 直连超时不要死等）
  python -X utf8 -B tools/verify_doi.py search "cross-domain analogical reasoning scientific discovery" --date-from 2024-01-01 --n 5
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

UA = "ECP-LiteratureVerifier/1.0 (mailto:research@example.local)"


def _get_json(url: str, timeout: float = 15.0):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def verify_doi(doi: str) -> dict:
    clean = doi.strip().removeprefix("https://doi.org/").removeprefix("http://doi.org/")
    url = "https://api.crossref.org/works/" + urllib.parse.quote(clean, safe="")
    try:
        msg = _get_json(url)["message"]
        titles = msg.get("title") or []
        year = None
        for key in ("published-print", "published-online", "issued"):
            if msg.get(key, {}).get("date-parts"):
                year = msg[key]["date-parts"][0][0]
                break
        return {
            "doi": clean, "exists": True,
            "title": titles[0] if titles else "",
            "year": year,
            "container": (msg.get("container-title") or [""])[0],
            "type": msg.get("type"),
        }
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"doi": clean, "exists": False, "reason": "Crossref 404：该 DOI 不存在（疑似 AI 幻觉编造）"}
        return {"doi": clean, "exists": None, "reason": f"网络/HTTP 错误（未能确认真伪，不等于不存在）: HTTP {e.code}"}
    except Exception as e:
        return {"doi": clean, "exists": None, "reason": f"网络超时或解析异常（未能确认真伪，不等于不存在）: {type(e).__name__}"}


def search_openalex(query: str, date_from: str, n: int) -> list[dict]:
    q = urllib.parse.urlencode({
        "search": query, "filter": f"from_publication_date:{date_from}",
        "per-page": str(n), "sort": "relevance_score:desc",
    })
    data = _get_json(f"https://api.openalex.org/works?{q}")
    out = []
    for w in data.get("results", []):
        loc = w.get("primary_location") or {}
        out.append({
            "title": w.get("title"), "year": w.get("publication_year"),
            "doi": w.get("doi"), "type": w.get("type"),
            "cited_by": w.get("cited_by_count"),
            "landing_url": loc.get("landing_page_url"),
        })
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify-doi")
    v.add_argument("dois", nargs="+")
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--date-from", default="2024-01-01")
    s.add_argument("--n", type=int, default=5)
    args = ap.parse_args()
    if args.cmd == "verify-doi":
        res = [verify_doi(d) for d in args.dois]
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if all(r["exists"] for r in res) else 1
    res = search_openalex(args.query, args.date_from, args.n)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
