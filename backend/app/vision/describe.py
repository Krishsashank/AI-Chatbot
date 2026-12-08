import base64
from typing import Any

import httpx

from app.config import get_settings
from app.llm.router import GROQ_BASE_URL, OPENROUTER_BASE_URL


async def describe_image(
    image_bytes: bytes,
    mime_type: str = "image/png",
    user_prompt: str = "",
) -> dict[str, Any]:
    """Extracts problem statements, equations, code errors, or whiteboard diagrams
    from an uploaded image using OpenRouter free vision or Groq vision fallback.
    """
    settings = get_settings()
    b64 = base64.b64encode(image_bytes).decode("ascii")
    data_url = f"data:{mime_type};base64,{b64}"

    instruction = (
        "Analyze this student-uploaded image carefully. "
        "Transcribe any handwritten math/equations, code snippets, stack traces, terminal errors, "
        "or whiteboard diagrams verbatim, then summarize the structure clearly so the study assistant "
        "can solve, debug, or explain it."
    )
    if user_prompt:
        instruction += f" Student question context: {user_prompt}"

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": instruction},
                {"type": "image_url", "image_url": {"url": data_url}},
            ],
        }
    ]

    providers: list[tuple[str, str, str, str]] = []
    if settings.openrouter_api_key:
        for m in dict.fromkeys([
            settings.openrouter_vision_model,
            "google/gemma-4-31b-it:free",
            "google/gemma-4-26b-a4b-it:free",
            "nvidia/nemotron-3.5-super-vl:free",
        ]):
            if m:
                providers.append(("openrouter", OPENROUTER_BASE_URL, settings.openrouter_api_key, m))
    if settings.groq_api_key and settings.groq_vision_model:
        providers.append(
            (
                "groq",
                GROQ_BASE_URL,
                settings.groq_api_key,
                settings.groq_vision_model,
            )
        )

    if not providers:
        return {
            "description": (
                "[Image received, but neither OPENROUTER_API_KEY nor GROQ_API_KEY is configured "
                "for vision extraction. Add a key in .env to parse handwritten notes or error screenshots.]"
            ),
            "provider": "none",
        }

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
            try:
                resp = await client.post(
                    url,
                    headers=headers,
                    json={
                        "model": model,
                        "messages": messages,
                        "max_tokens": 1000,
                        "temperature": 0.1,
                    },
                )
                if resp.status_code < 400:
                    data = resp.json()
                    text = data["choices"][0]["message"].get("content", "").strip()
                    return {
                        "description": text,
                        "provider": provider_name,
                        "model": model,
                    }
                errors.append(f"{provider_name} HTTP {resp.status_code}: {resp.text[:160]}")
            except (httpx.HTTPError, KeyError, IndexError) as exc:
                errors.append(f"{provider_name}: {exc}")

    return {
        "description": f"[Vision extraction failed: {' | '.join(errors)}]",
        "provider": "error",
    }
