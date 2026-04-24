"""
Paper-search helpers against OpenAlex and Semantic Scholar.

Self-contained (no project-local imports) so this folder can be hosted
on FastMCP Cloud without bringing the rest of the repo along.

All functions return a consistent schema:

  {
    "title":          str,
    "authors":        list[str],
    "year":           int | None,
    "venue":          str,
    "doi":            str,     # bare, no https:// prefix
    "openalex_id":    str,     # W-prefixed, empty if unknown
    "s2_paper_id":    str,     # SS corpus id, empty if unknown
    "abstract":       str,     # may be empty
    "citation_count": int,
    "url":            str,
  }
"""

from __future__ import annotations

import os
import re
import time
from typing import Any

import requests


OA_BASE = "https://api.openalex.org"
S2_BASE = "https://api.semanticscholar.org/graph/v1"

DEFAULT_TIMEOUT = 30
DEFAULT_UA = "PaperOrchestra-MCP/1.0"


# ── Auth helpers ──────────────────────────────────────────────────────────

def _openalex_auth() -> tuple[dict[str, str], dict[str, str]]:
    """Return (headers, extra_params) for OpenAlex polite-pool or premium."""
    api_key = os.environ.get("OPENALEX_API_KEY")
    email = os.environ.get("OPENALEX_EMAIL")
    headers = {"User-Agent": DEFAULT_UA}
    extra: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    elif email:
        extra["mailto"] = email
        headers["User-Agent"] = f"{DEFAULT_UA} (mailto:{email})"
    return headers, extra


def _s2_auth() -> dict[str, str]:
    """Semantic Scholar: optional API key from S2_API_KEY or SEMANTIC_SCHOLAR_API_KEY."""
    headers = {"User-Agent": DEFAULT_UA}
    key = os.environ.get("S2_API_KEY") or os.environ.get("SEMANTIC_SCHOLAR_API_KEY")
    if key:
        headers["x-api-key"] = key
    return headers


# ── Response normalizers ──────────────────────────────────────────────────

_PAPER_KEYS = (
    "title", "authors", "year", "venue", "doi", "openalex_id",
    "s2_paper_id", "abstract", "citation_count", "url",
)


def _reconstruct_abstract(inv: dict | None) -> str:
    if not inv:
        return ""
    pos: dict[int, str] = {}
    for w, ixs in inv.items():
        for i in ixs:
            pos[i] = w
    return " ".join(pos[i] for i in sorted(pos))


def _norm_doi(d: str | None) -> str:
    if not d:
        return ""
    return str(d).replace("https://doi.org/", "").replace("http://doi.org/", "").strip("/").lower()


def _norm_oaid(s: str | None) -> str:
    if not s:
        return ""
    m = re.search(r"(W\d{3,})", str(s))
    return m.group(1) if m else ""


def _openalex_to_paper(w: dict) -> dict:
    authors = [
        (a.get("author") or {}).get("display_name", "")
        for a in (w.get("authorships") or [])
    ]
    venue = ((w.get("primary_location") or {}).get("source") or {}).get("display_name", "") or ""
    return {
        "title": (w.get("title") or "").strip(),
        "authors": [a for a in authors if a],
        "year": w.get("publication_year"),
        "venue": venue,
        "doi": _norm_doi(w.get("doi")),
        "openalex_id": _norm_oaid(w.get("id")),
        "s2_paper_id": "",
        "abstract": _reconstruct_abstract(w.get("abstract_inverted_index")),
        "citation_count": int(w.get("cited_by_count") or 0),
        "url": w.get("id") or "",
    }


def _s2_to_paper(p: dict) -> dict:
    return {
        "title": (p.get("title") or "").strip(),
        "authors": [a.get("name", "") for a in (p.get("authors") or []) if a.get("name")],
        "year": p.get("year"),
        "venue": (p.get("venue") or "") if isinstance(p.get("venue"), str)
                 else ((p.get("publicationVenue") or {}).get("name", "") or ""),
        "doi": _norm_doi((p.get("externalIds") or {}).get("DOI")),
        "openalex_id": "",
        "s2_paper_id": p.get("paperId", "") or "",
        "abstract": (p.get("abstract") or "").strip(),
        "citation_count": int(p.get("citationCount") or 0),
        "url": p.get("url") or f"https://www.semanticscholar.org/paper/{p.get('paperId','')}",
    }


# ── Retry wrapper ─────────────────────────────────────────────────────────

def _get_json(url: str, headers: dict, params: dict, timeout: int, max_retries: int = 4) -> dict | None:
    last_err: Exception | None = None
    for attempt in range(max_retries):
        try:
            r = requests.get(url, headers=headers, params=params, timeout=timeout)
            if r.status_code == 429:
                wait = int(r.headers.get("Retry-After", 2 ** attempt))
                time.sleep(wait)
                continue
            if r.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            if not r.text.strip():
                time.sleep(2 ** attempt)
                continue
            r.raise_for_status()
            return r.json()
        except Exception as e:
            last_err = e
            time.sleep(2 ** attempt)
    return None


# ── Public search functions ───────────────────────────────────────────────

def search_openalex(query: str, limit: int = 10, timeout: int = DEFAULT_TIMEOUT) -> list[dict]:
    """Full-text search OpenAlex for works matching `query`. Returns up to `limit` papers."""
    headers, extra = _openalex_auth()
    params = {
        "search": query,
        "per-page": max(1, min(limit, 25)),
        "select": "id,doi,title,authorships,publication_year,primary_location,"
                  "abstract_inverted_index,cited_by_count",
        **extra,
    }
    data = _get_json(f"{OA_BASE}/works", headers, params, timeout)
    if not data:
        return []
    results = data.get("results") or []
    return [_openalex_to_paper(w) for w in results]


def search_semantic_scholar(query: str, limit: int = 10, timeout: int = DEFAULT_TIMEOUT) -> list[dict]:
    """Full-text (keyword) search Semantic Scholar. Returns up to `limit` papers."""
    headers = _s2_auth()
    params = {
        "query": query,
        "limit": max(1, min(limit, 25)),
        "fields": "paperId,title,authors,year,venue,publicationVenue,abstract,"
                  "citationCount,externalIds,url",
    }
    data = _get_json(f"{S2_BASE}/paper/search", headers, params, timeout)
    if not data:
        return []
    results = data.get("data") or []
    return [_s2_to_paper(p) for p in results]


def search_s2_snippets(
    query: str,
    limit: int = 15,
    year_min: int | None = None,
    year_max: int | None = None,
    fields_of_study: list[str] | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> list[dict]:
    """Dense (embedding-based) snippet search via Semantic Scholar.

    Returns snippet-level matches from paper title / abstract / body, each with:
      - paper metadata (title, authors, year, corpus/paper IDs)
      - snippet_text         — the actual passage that matched
      - snippet_kind         — 'title' | 'abstract' | 'body'
      - section              — section title (if snippet came from body)
      - dense_similarity     — neural embedding score (0-1 range)
      - ref_mentions         — corpus IDs of papers CITED WITHIN this snippet
                               (bonus citation-graph signal for free)

    Use this to complement keyword search — catches papers where the concept
    matches but the wording differs. Especially useful for interdisciplinary
    queries where domain vocabulary varies.

    Params:
      query          : natural-language query
      limit          : max snippets (1-400; S2 caps at 400)
      year_min/max   : optional publication-year filter
      fields_of_study: optional e.g. ['Computer Science', 'Environmental Science']
    """
    headers = _s2_auth()
    params: dict = {
        "query": query,
        "limit": max(1, min(limit, 400)),
    }
    # Year filter uses S2's "year" param in "min-max" form
    if year_min and year_max:
        params["year"] = f"{year_min}-{year_max}"
    elif year_min:
        params["year"] = f"{year_min}-"
    elif year_max:
        params["year"] = f"-{year_max}"
    if fields_of_study:
        params["fieldsOfStudy"] = ",".join(fields_of_study)

    data = _get_json(f"{S2_BASE}/snippet/search", headers, params, timeout)
    if not data:
        return []

    out: list[dict] = []
    for item in data.get("data") or []:
        paper = item.get("paper") or {}
        snippet = item.get("snippet") or {}
        score = float(item.get("score") or 0.0)

        paper_id = paper.get("paperId") or ""
        corpus_id = paper.get("corpusId")
        if not paper_id and not corpus_id:
            continue

        # Authors in snippet API are a nested list: [[name1, name2, ...]]
        authors_field = paper.get("authors") or []
        if authors_field and isinstance(authors_field[0], list):
            authors = [a for a in authors_field[0] if a]
        else:
            authors = [a.get("name", "") for a in authors_field if isinstance(a, dict)]

        snippet_offset = snippet.get("snippetOffset") or {}
        annotations = snippet.get("annotations") or {}
        ref_mentions_raw = annotations.get("refMentions") or []
        ref_mentions = [
            rm.get("matchedPaperCorpusId")
            for rm in ref_mentions_raw
            if isinstance(rm, dict) and rm.get("matchedPaperCorpusId")
        ]

        url = (
            f"https://www.semanticscholar.org/paper/{paper_id}" if paper_id
            else f"https://api.semanticscholar.org/CorpusID:{corpus_id}"
        )

        out.append({
            # Standard paper fields (consistent with other tools)
            "title": (paper.get("title") or "").strip() or "Untitled",
            "authors": [a for a in authors if a],
            "year": paper.get("year"),
            "venue": "",
            "doi": "",
            "openalex_id": "",
            "s2_paper_id": paper_id,
            "corpus_id": corpus_id,
            "abstract": "",  # snippet API doesn't return full abstract
            "citation_count": 0,
            "url": url,

            # Snippet-specific fields (the interesting part)
            "snippet_text": snippet.get("text", ""),
            "snippet_kind": snippet.get("snippetKind", "unknown"),
            "section": snippet.get("section", ""),
            "dense_similarity": score,
            "snippet_offset_start": snippet_offset.get("start", 0),
            "snippet_offset_end": snippet_offset.get("end", 0),
            "ref_mentions": ref_mentions,
        })
    return out


def expand_citations(paper_id: str, direction: str = "both",
                     limit: int = 25, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Expand a paper's citation network via OpenAlex.

    Args:
        paper_id:  OpenAlex W-id, canonical URL, or DOI.
        direction: "referenced" (papers it cites), "cited_by" (papers that cite it),
                   or "both" (default).
        limit:     per-direction cap.

    Returns:
        {"referenced_works": [...], "cited_by": [...]}
    """
    headers, extra = _openalex_auth()

    # Resolve to a W-id
    work_id = _norm_oaid(paper_id)
    if not work_id and "/" in paper_id:
        # Could be a DOI — look it up
        doi = _norm_doi(paper_id)
        data = _get_json(f"{OA_BASE}/works/doi:{doi}", headers, extra, timeout)
        if data:
            work_id = _norm_oaid(data.get("id"))

    out: dict[str, list[dict]] = {"referenced_works": [], "cited_by": []}
    if not work_id:
        return out

    # Referenced works
    if direction in ("referenced", "both"):
        data = _get_json(f"{OA_BASE}/works/{work_id}", headers,
                         {"select": "referenced_works", **extra}, timeout)
        ref_urls = (data or {}).get("referenced_works", []) or []
        for u in ref_urls[:limit]:
            wid = _norm_oaid(u)
            if not wid:
                continue
            w = _get_json(f"{OA_BASE}/works/{wid}", headers, extra, timeout)
            if w:
                out["referenced_works"].append(_openalex_to_paper(w))

    # Cited-by
    if direction in ("cited_by", "both"):
        params = {
            "filter": f"cites:{work_id}",
            "per-page": max(1, min(limit, 25)),
            "select": "id,doi,title,authorships,publication_year,primary_location,"
                      "abstract_inverted_index,cited_by_count",
            **extra,
        }
        data = _get_json(f"{OA_BASE}/works", headers, params, timeout)
        results = (data or {}).get("results") or []
        out["cited_by"] = [_openalex_to_paper(w) for w in results]

    return out


def lookup_by_doi(doi: str, timeout: int = DEFAULT_TIMEOUT) -> dict | None:
    """Fetch a single paper by DOI via OpenAlex."""
    headers, extra = _openalex_auth()
    clean = _norm_doi(doi)
    if not clean:
        return None
    data = _get_json(f"{OA_BASE}/works/doi:{clean}", headers, extra, timeout)
    if not data:
        return None
    return _openalex_to_paper(data)
