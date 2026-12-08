from typing import Any

import httpx
from ddgs import DDGS
from pydantic import BaseModel, Field

from app.config import get_settings


class WebSearchArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=240)
    max_results: int = Field(default=5, ge=1, le=8)


async def run_web_search(args: WebSearchArgs) -> dict[str, Any]:
    settings = get_settings()
    if settings.tavily_api_key:
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": settings.tavily_api_key,
                        "query": args.query,
                        "max_results": args.max_results,
                    },
                )
                if resp.status_code < 400:
                    data = resp.json()
                    results = [
                        {
                            "title": r.get("title", ""),
                            "url": r.get("url", ""),
                            "snippet": r.get("content", "")[:320],
                        }
                        for r in data.get("results", [])
                    ]
                    return {"provider": "tavily", "query": args.query, "results": results}
        except httpx.HTTPError:
            pass

    try:
        raw = DDGS().text(args.query, max_results=args.max_results)
        results = [
            {
                "title": item.get("title", ""),
                "url": item.get("href", ""),
                "snippet": item.get("body", "")[:320],
            }
            for item in (raw or [])
        ]
        return {"provider": "duckduckgo", "query": args.query, "results": results}
    except Exception as exc:
        return {
            "provider": "duckduckgo",
            "query": args.query,
            "results": [],
            "error": str(exc),
        }
