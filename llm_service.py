from __future__ import annotations

from typing import Any

import requests

from app_config import settings
from app_prompts import SYSTEM_PROMPT, build_user_prompt


class LLMError(RuntimeError):
    pass


def _extract_output_text(response_json: dict[str, Any]) -> str:
    if isinstance(response_json.get("output_text"), str) and response_json["output_text"].strip():
        return response_json["output_text"].strip()
    output_items = response_json.get("output", [])
    parts: list[str] = []
    for item in output_items:
        for content in item.get("content", []):
            if content.get("type") in {"output_text", "text"} and content.get("text"):
                parts.append(content["text"])
    return "\n".join(part.strip() for part in parts if part.strip()).strip()


def _extract_web_sources(response_json: dict[str, Any]) -> list[str]:
    sources: list[str] = []
    seen: set[str] = set()
    for item in response_json.get("output", []):
        if item.get("type") == "web_search_call":
            action = item.get("action", {})
            for source in action.get("sources", []):
                url = source.get("url")
                title = source.get("title", "")
                if url and url not in seen:
                    seen.add(url)
                    sources.append(f"- {title} — {url}" if title else f"- {url}")
    return sources


def generate_pitch_analysis(
    *,
    product_query: str,
    resolved_product: dict[str, Any],
    product_resolution_notes: list[str],
    shortlist: list[dict[str, Any]],
    file_diagnostics: dict[str, Any],
    enable_internet: bool,
) -> str:
    if not settings.openai_api_key:
        raise LLMError("OPENAI_API_KEY is not configured.")
    payload: dict[str, Any] = {
        "model": settings.openai_model,
        "reasoning": {"effort": "low"},
        "input": [
            {"role": "system", "content": [{"type": "input_text", "text": SYSTEM_PROMPT}]},
            {"role": "user", "content": [{"type": "input_text", "text": build_user_prompt(product_query=product_query, resolved_product=resolved_product, product_resolution_notes=product_resolution_notes, shortlist=shortlist, file_diagnostics=file_diagnostics, enable_internet=enable_internet)}]},
        ],
    }
    if enable_internet:
        payload["tools"] = [{"type": "web_search"}]
        payload["tool_choice"] = "auto"
        payload["include"] = ["web_search_call.action.sources"]
    try:
        response = requests.post(
            f"{settings.openai_base_url.rstrip('/')}/responses",
            headers={"Authorization": f"Bearer {settings.openai_api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=settings.request_timeout_seconds,
        )
    except requests.RequestException as error:
        raise LLMError(f"OpenAI API request failed: {error}") from error
    if response.status_code >= 400:
        raise LLMError(f"OpenAI API error {response.status_code}: {response.text}")
    response_json = response.json()
    output_text = _extract_output_text(response_json)
    if not output_text:
        raise LLMError("The model response did not contain readable output text.")
    sources = _extract_web_sources(response_json) if enable_internet else []
    if sources and "Internet sources consulted" not in output_text:
        output_text = f"{output_text}\n\nInternet sources consulted:\n" + "\n".join(sources)
    return output_text
