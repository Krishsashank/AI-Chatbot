import hashlib
import json
from dataclasses import dataclass
from typing import Any, AsyncIterator

import httpx

from app.config import Settings, get_settings
from app.db.models import Database, get_db, utc_now_iso


GROQ_BASE_URL = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1/chat/completions"


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[dict[str, Any]]
    provider: str
    model: str
    cached: bool = False


class LLMRouterError(RuntimeError):
    pass


class LLMRouter:
    """Routes chat completions to Groq first and falls back to OpenRouter on 429/5xx/errors."""

    def __init__(self, settings: Settings | None = None, db: Database | None = None) -> None:
        self.settings = settings or get_settings()
        self.db = db or get_db()

    def _cache_key(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        tier: str,
    ) -> str:
        payload = json.dumps(
            {"messages": messages, "tools": tools or [], "tier": tier},
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _get_cached(self, key: str) -> LLMResponse | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT response_json FROM response_cache WHERE cache_key = ?", (key,)
            ).fetchone()
        if not row:
            return None
        data = json.loads(row["response_json"])
        return LLMResponse(
            content=data.get("content", ""),
            tool_calls=data.get("tool_calls", []),
            provider=data.get("provider", "cache"),
            model=data.get("model", "cache"),
            cached=True,
        )

    def _save_cache(self, key: str, resp: LLMResponse) -> None:
        if resp.tool_calls or not resp.content.strip():
            return
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO response_cache (cache_key, response_json, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    response_json = excluded.response_json,
                    created_at = excluded.created_at
                """,
                (
                    key,
                    json.dumps(
                        {
                            "content": resp.content,
                            "tool_calls": resp.tool_calls,
                            "provider": resp.provider,
                            "model": resp.model,
                        }
                    ),
                    utc_now_iso(),
                ),
            )

    def _provider_order(self, tier: str) -> list[tuple[str, str, str, str]]:
        """Returns list of (provider_name, url, api_key, model) with resilient model fallbacks."""
        providers: list[tuple[str, str, str, str]] = []
        if self.settings.groq_api_key:
            primary = (
                self.settings.groq_fast_model
                if tier == "fast"
                else self.settings.groq_reasoning_model
            )
            groq_candidates = [primary, "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]
            seen_g: set[str] = set()
            for m in groq_candidates:
                if m and m not in seen_g:
                    seen_g.add(m)
                    providers.append(("groq", GROQ_BASE_URL, self.settings.groq_api_key, m))
        if self.settings.openrouter_api_key:
            or_candidates = [
                self.settings.openrouter_model,
                "google/gemma-4-31b-it:free",
                "google/gemma-4-26b-a4b-it:free",
                "nvidia/nemotron-3.5-lightning:free",
            ]
            seen_o: set[str] = set()
            for m in or_candidates:
                if m and m not in seen_o:
                    seen_o.add(m)
                    providers.append(("openrouter", OPENROUTER_BASE_URL, self.settings.openrouter_api_key, m))
        return providers

    def has_live_provider(self) -> bool:
        return bool(self.settings.groq_api_key or self.settings.openrouter_api_key)

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tier: str = "reasoning",
        temperature: float = 0.25,
        use_cache: bool = True,
    ) -> LLMResponse:
        if use_cache and not tools:
            key = self._cache_key(messages, tools, tier)
            cached = self._get_cached(key)
            if cached:
                return cached
        else:
            key = ""

        providers = self._provider_order(tier)
        if not providers:
            raise LLMRouterError(
                "No LLM API key configured. Set GROQ_API_KEY or OPENROUTER_API_KEY in .env."
            )

        errors: list[str] = []
        async with httpx.AsyncClient(timeout=45.0) as client:
            for provider_name, url, api_key, model in providers:
                headers = {
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                }
                if provider_name == "openrouter":
                    headers["HTTP-Referer"] = "http://localhost:3000"
                    headers["X-Title"] = "Academic Workbench Assistant"

                body: dict[str, Any] = {
                    "model": model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": 1600,
                }
                if tools:
                    body["tools"] = tools
                    body["tool_choice"] = "auto"

                try:
                    resp = await client.post(url, headers=headers, json=body)
                    if resp.status_code in (429, 500, 502, 503, 504):
                        errors.append(f"{provider_name} HTTP {resp.status_code}")
                        continue
                    if resp.status_code >= 400:
                        errors.append(
                            f"{provider_name} HTTP {resp.status_code}: {resp.text[:220]}"
                        )
                        continue

                    data = resp.json()
                    choice = data["choices"][0]["message"]
                    content = choice.get("content") or ""
                    tool_calls = choice.get("tool_calls") or []
                    result = LLMResponse(
                        content=content,
                        tool_calls=tool_calls,
                        provider=provider_name,
                        model=model,
                    )
                    if use_cache and key and not tool_calls:
                        self._save_cache(key, result)
                    return result
                except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
                    errors.append(f"{provider_name}: {exc}")
                    continue

        raise LLMRouterError("All LLM providers failed: " + " | ".join(errors))

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tier: str = "reasoning",
        temperature: float = 0.25,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yields delta events {'type': 'token', 'text': ...} or {'type': 'meta', ...}."""
        providers = self._provider_order(tier)
        if not providers:
            raise LLMRouterError(
                "No LLM API key configured. Set GROQ_API_KEY or OPENROUTER_API_KEY in .env."
            )

        errors: list[str] = []
        async with httpx.AsyncClient(timeout=60.0) as client:
            for provider_name, url, api_key, model in providers:
                headers = {
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                }
                if provider_name == "openrouter":
                    headers["HTTP-Referer"] = "http://localhost:3000"
                    headers["X-Title"] = "Academic Workbench Assistant"

                body = {
                    "model": model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": 1600,
                    "stream": True,
                }
                try:
                    async with client.stream("POST", url, headers=headers, json=body) as resp:
                        if resp.status_code in (429, 500, 502, 503, 504):
                            errors.append(f"{provider_name} HTTP {resp.status_code}")
                            continue
                        if resp.status_code >= 400:
                            text = await resp.aread()
                            errors.append(
                                f"{provider_name} HTTP {resp.status_code}: {text.decode('utf-8', 'ignore')[:200]}"
                            )
                            continue

                        yield {"type": "meta", "provider": provider_name, "model": model}
                        async for line in resp.aiter_lines():
                            if not line or not line.startswith("data:"):
                                continue
                            raw = line[5:].strip()
                            if raw == "[DONE]":
                                return
                            try:
                                chunk = json.loads(raw)
                                delta = chunk["choices"][0].get("delta", {})
                                text = delta.get("content")
                                if text:
                                    yield {"type": "token", "text": text}
                            except (json.JSONDecodeError, KeyError, IndexError):
                                continue
                        return
                except httpx.HTTPError as exc:
                    errors.append(f"{provider_name}: {exc}")
                    continue

        raise LLMRouterError("Streaming failed across providers: " + " | ".join(errors))
