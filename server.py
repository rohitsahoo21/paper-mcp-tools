"""
FastMCP server exposing paper-search tools for multi-agent literature review.

Deploy:
  - FastMCP Cloud: push this folder to a GitHub repo; point FastMCP Cloud at server.py
  - Local test:    `pip install -r requirements.txt && fastmcp run server.py`

Tools exposed:
  - search_openalex(query, limit)            → list of papers
  - search_semantic_scholar(query, limit)    → list of papers
  - expand_citations(paper_id, direction,    → {referenced_works, cited_by}
                     limit)
  - lookup_by_doi(doi)                       → paper | null

All tools are stateless and read-only. Any writes to shared memory happen
in the orchestrator after the agent session returns.

Environment variables (optional but recommended):
  OPENALEX_EMAIL     — puts you in the polite pool (higher rate limits)
  OPENALEX_API_KEY   — premium tier (Bearer auth)
  S2_API_KEY         — Semantic Scholar premium key
"""

from __future__ import annotations

from fastmcp import FastMCP

from paper_search import (
    expand_citations as _expand_citations,
    lookup_by_doi as _lookup_by_doi,
    search_openalex as _search_openalex,
    search_s2_snippets as _search_s2_snippets,
    search_semantic_scholar as _search_semantic_scholar,
)


mcp = FastMCP(
    name="paper-orchestra-research",
    instructions=(
        "Tools for searching academic literature. Use these inside a ReAct loop:\n"
        "• search_openalex and search_semantic_scholar for keyword queries\n"
        "• expand_citations to walk the reference/citation graph from a known paper\n"
        "• lookup_by_doi to fetch metadata for a specific DOI\n\n"
        "All tools are stateless and return a consistent paper schema with "
        "title, authors, year, venue, doi, openalex_id, abstract, citation_count."
    ),
)


@mcp.tool
def search_openalex(query: str, limit: int = 10) -> list[dict]:
    """Full-text search OpenAlex for academic papers matching the query.

    Args:
        query: Natural-language search string (e.g. "burn severity ecoregion boreal").
               Keywords, short phrases, or concept terms all work.
        limit: Max number of papers to return (default 10, max 25).

    Returns:
        List of paper dicts, each with fields:
          title, authors, year, venue, doi, openalex_id,
          abstract, citation_count, url.
        Returns an empty list on API failure.
    """
    return _search_openalex(query, limit=limit)


@mcp.tool
def search_semantic_scholar(query: str, limit: int = 10) -> list[dict]:
    """Full-text (KEYWORD) search Semantic Scholar for academic papers.

    Useful as a complement to OpenAlex — the two indexes differ on coverage.
    For best recall, run the same query through both.

    For SEMANTIC / concept-level matching (finds papers that talk about the same
    thing even with different wording), use search_s2_snippets instead.

    Args:
        query: Natural-language search string.
        limit: Max number of papers to return (default 10, max 25).

    Returns:
        List of paper dicts (same schema as search_openalex).
        Returns an empty list on API failure.
    """
    return _search_semantic_scholar(query, limit=limit)


@mcp.tool
def search_s2_snippets(
    query: str,
    limit: int = 15,
    year_min: int | None = None,
    year_max: int | None = None,
    fields_of_study: list[str] | None = None,
) -> list[dict]:
    """DENSE (embedding-based) snippet search via Semantic Scholar.

    Unlike keyword search, this uses neural embeddings to find papers where
    the CONCEPT matches your query — even if the wording differs. Returns
    snippet-level matches (from title / abstract / body) with:
      - snippet_text: the actual passage that matched
      - snippet_kind: 'title' | 'abstract' | 'body'
      - section: section title if from body
      - dense_similarity: embedding score (0-1)
      - ref_mentions: corpus IDs of papers CITED WITHIN this snippet
                      (free citation-graph signal)

    Use this as a complement to keyword search, especially for interdisciplinary
    queries where domain vocabulary varies across fields.

    Args:
        query: Natural-language query (full sentences work better than keywords)
        limit: Max snippets to return (default 15, max 400)
        year_min/year_max: Optional publication-year filter
        fields_of_study: Optional list (e.g. ['Environmental Science', 'Computer Science'])

    Returns:
        List of snippet dicts with paper metadata + snippet-specific fields.
    """
    return _search_s2_snippets(
        query=query, limit=limit,
        year_min=year_min, year_max=year_max,
        fields_of_study=fields_of_study,
    )


@mcp.tool
def expand_citations(paper_id: str, direction: str = "both", limit: int = 25) -> dict:
    """Expand a paper's citation network via OpenAlex.

    Use this AFTER you have a confirmed relevant paper, to discover other
    papers in its immediate bibliometric neighborhood — often surfaces
    relevant work that keyword search misses.

    Args:
        paper_id: Either an OpenAlex W-id (e.g. "W1812730403") or a DOI
                  (e.g. "10.1038/s44304-025-00113-3"). Canonical URLs also work.
        direction: "referenced" → papers THIS paper cites
                   "cited_by"   → papers that cite this paper
                   "both"       → both directions (default)
        limit: Max results per direction (default 25).

    Returns:
        {"referenced_works": [paper, ...], "cited_by": [paper, ...]}
        Each direction may be an empty list if no signal is available.
    """
    return _expand_citations(paper_id, direction=direction, limit=limit)


@mcp.tool
def lookup_by_doi(doi: str) -> dict | None:
    """Fetch a single paper's metadata by DOI via OpenAlex.

    Args:
        doi: DOI string (with or without "https://doi.org/" prefix).

    Returns:
        Paper dict (same schema as search_openalex), or None if not found.
    """
    return _lookup_by_doi(doi)


if __name__ == "__main__":
    mcp.run()
