# Paper Orchestra — MCP Tools

FastMCP server exposing paper-search tools for multi-agent scientific literature discovery. Designed for deployment to **FastMCP Cloud**.

## Tools

| Tool | Purpose |
|---|---|
| `search_openalex(query, limit)` | Full-text search OpenAlex |
| `search_semantic_scholar(query, limit)` | Full-text search Semantic Scholar |
| `expand_citations(paper_id, direction, limit)` | Walk a paper's reference / citation graph |
| `lookup_by_doi(doi)` | Fetch one paper by DOI |

All tools are **stateless and read-only**. They return a consistent paper schema:

```json
{
  "title": "...",
  "authors": ["...", "..."],
  "year": 2023,
  "venue": "...",
  "doi": "10.xxxx/xxxx",
  "openalex_id": "W12345",
  "s2_paper_id": "...",
  "abstract": "...",
  "citation_count": 0,
  "url": "..."
}
```

## Deploy to FastMCP Cloud

1. Push this folder to a GitHub repo (as the repo root or a subdirectory).
2. In FastMCP Cloud, point at this directory. The entrypoint is `server:mcp`.
3. Set env vars (recommended):
   - `OPENALEX_EMAIL` — puts you in OpenAlex's free polite pool (higher rate limits)
   - `OPENALEX_API_KEY` — premium tier (optional, takes precedence)
   - `S2_API_KEY` — Semantic Scholar premium key (optional)
4. FastMCP Cloud will return a server URL and bearer token — use those to connect from the orchestrator.

## Local test

```bash
pip install -r requirements.txt
cp .env.example .env
# fill in OPENALEX_EMAIL at least
fastmcp run server.py
```

Or test the tool functions directly:

```bash
python -c "from paper_search import search_openalex; import json; print(json.dumps(search_openalex('pyrome burn severity', limit=3), indent=2))"
```

## Notes

- Rate limits: OpenAlex polite pool (with `mailto`) is generous; anonymous is heavily throttled. Always set `OPENALEX_EMAIL`.
- Retries: all tools have built-in exponential backoff for 429s and 5xx.
- Timeouts: 30s per request; increase via the underlying function if needed.
- Schemas stay stable across tools so the LLM agent can process results uniformly.
