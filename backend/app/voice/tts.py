import base64
import re
from typing import Any

import httpx

from app.config import get_settings


SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"

TARGET_LANG_MAP = {
    "en": "en-IN",
    "hi": "hi-IN",
    "te": "te-IN",
    "hinglish": "hi-IN",
}

SPEAKER_MAP = {
    "en-IN": "anushka",
    "hi-IN": "abhilash",
    "te-IN": "manisha",
}


def split_sentences_for_tts(text: str, max_chars: int = 450) -> list[str]:
    """Splits LLM output into sentence chunks so TTS can start playback immediately."""
    cleaned = re.sub(r"```[\s\S]*?```", " code block omitted ", text)
    cleaned = re.sub(r"[*_`#>\[\]]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return []
    raw_sentences = re.split(r"(?<=[.!?।])\s+", cleaned)
    chunks: list[str] = []
    current = ""
    for sent in raw_sentences:
        if len(current) + len(sent) + 1 <= max_chars:
            current = f"{current} {sent}".strip()
        else:
            if current:
                chunks.append(current)
            current = sent[:max_chars]
    if current:
        chunks.append(current)
    return chunks


async def synthesize_speech(
    text: str,
    language: str = "en",
) -> dict[str, Any]:
    """Synthesizes speech with Sarvam Bulbul TTS; returns base64 WAV audio or fallback signal for Web Speech API."""
    settings = get_settings()
    target_lang = TARGET_LANG_MAP.get(language, "en-IN")
    if not settings.sarvam_api_key:
        return {
            "audio_base64": None,
            "mime_type": None,
            "provider": "browser-fallback",
            "language_code": target_lang,
            "text": text,
        }

    # Sarvam TTS accepts up to 500 chars per input item; synthesize first 2 chunks cleanly
    chunks = split_sentences_for_tts(text, max_chars=480)
    if not chunks:
        return {"audio_base64": None, "mime_type": None, "provider": "none", "text": ""}

    speaker = SPEAKER_MAP.get(target_lang, "anushka")
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                SARVAM_TTS_URL,
                headers={
                    "api-subscription-key": settings.sarvam_api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "inputs": chunks[:2],
                    "target_language_code": target_lang,
                    "speaker": speaker,
                    "pitch": 0,
                    "pace": 1.0,
                    "loudness": 1.2,
                    "speech_sample_rate": 16000,
                    "enable_preprocessing": True,
                    "model": "bulbul:v2",
                },
            )
            if resp.status_code < 400:
                data = resp.json()
                audios = data.get("audios") or []
                if audios:
                    return {
                        "audio_base64": audios[0],
                        "audio_chunks": audios,
                        "mime_type": "audio/wav",
                        "provider": "sarvam-bulbul",
                        "language_code": target_lang,
                    }
            return {
                "audio_base64": None,
                "mime_type": None,
                "provider": "browser-fallback",
                "language_code": target_lang,
                "error": f"Sarvam HTTP {resp.status_code}",
            }
    except httpx.HTTPError as exc:
        return {
            "audio_base64": None,
            "mime_type": None,
            "provider": "browser-fallback",
            "language_code": target_lang,
            "error": str(exc),
        }
