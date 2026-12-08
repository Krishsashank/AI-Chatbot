from typing import Any

import httpx

from app.config import get_settings


SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
SARVAM_TRANSLATE_URL = "https://api.sarvam.ai/translate"
GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

SARVAM_LANG_CODES = {
    "en": "en-IN",
    "hi": "hi-IN",
    "te": "te-IN",
    "hinglish": "hi-IN",
    "auto": "unknown",
}


async def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "recording.webm",
    content_type: str = "audio/webm",
    language: str = "auto",
) -> dict[str, Any]:
    """Speech-to-text using Sarvam (Saarika) primary for Indian languages/accents,
    falling back to Groq Whisper if Sarvam is unconfigured or errors.
    """
    settings = get_settings()
    errors: list[str] = []

    if settings.sarvam_api_key:
        lang_code = SARVAM_LANG_CODES.get(language, "unknown")
        try:
            async with httpx.AsyncClient(timeout=35.0) as client:
                resp = await client.post(
                    SARVAM_STT_URL,
                    headers={"api-subscription-key": settings.sarvam_api_key},
                    files={"file": (filename, audio_bytes, content_type)},
                    data={
                        "model": "saarika:v2.5",
                        "language_code": lang_code,
                    },
                )
                if resp.status_code < 400:
                    data = resp.json()
                    return {
                        "transcript": data.get("transcript", "").strip(),
                        "language_code": data.get("language_code", lang_code),
                        "provider": "sarvam",
                    }
                errors.append(f"sarvam HTTP {resp.status_code}: {resp.text[:180]}")
        except httpx.HTTPError as exc:
            errors.append(f"sarvam: {exc}")

    if settings.groq_api_key:
        try:
            form_data: dict[str, str] = {"model": "whisper-large-v3-turbo"}
            if language in ("en", "hi", "te"):
                form_data["language"] = language
            async with httpx.AsyncClient(timeout=35.0) as client:
                resp = await client.post(
                    GROQ_STT_URL,
                    headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                    files={"file": (filename, audio_bytes, content_type)},
                    data=form_data,
                )
                if resp.status_code < 400:
                    data = resp.json()
                    return {
                        "transcript": data.get("text", "").strip(),
                        "language_code": language,
                        "provider": "groq-whisper",
                    }
                errors.append(f"groq HTTP {resp.status_code}: {resp.text[:180]}")
        except httpx.HTTPError as exc:
            errors.append(f"groq: {exc}")

    return {
        "transcript": "",
        "language_code": language,
        "provider": "none",
        "error": " | ".join(errors) if errors else "Configure SARVAM_API_KEY or GROQ_API_KEY for speech-to-text.",
    }


async def translate_text(
    text: str,
    source_language_code: str = "en-IN",
    target_language_code: str = "te-IN",
) -> dict[str, Any]:
    settings = get_settings()
    if not settings.sarvam_api_key:
        return {
            "translated_text": text,
            "provider": "none",
            "error": "SARVAM_API_KEY is not configured.",
        }
    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.post(
            SARVAM_TRANSLATE_URL,
            headers={
                "api-subscription-key": settings.sarvam_api_key,
                "Content-Type": "application/json",
            },
            json={
                "input": text[:1000],
                "source_language_code": source_language_code,
                "target_language_code": target_language_code,
                "speaker_gender": "Male",
                "mode": "formal",
                "model": "mayura:v1",
            },
        )
        if resp.status_code < 400:
            data = resp.json()
            return {
                "translated_text": data.get("translated_text", text),
                "provider": "sarvam",
            }
        return {
            "translated_text": text,
            "provider": "sarvam",
            "error": f"HTTP {resp.status_code}: {resp.text[:180]}",
        }
