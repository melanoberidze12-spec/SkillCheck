"""Thin wrapper around OpenAI-compatible chat APIs.

Gemini and Groq both expose an OpenAI-compatible endpoint, so one client
works for both. Switch provider with AI_PROVIDER in .env.
"""
import json
import re

from django.conf import settings
from openai import OpenAI, OpenAIError

PROVIDERS = {
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "key_setting": "GEMINI_API_KEY",
        "default_model": "gemini-flash-latest",
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_setting": "GROQ_API_KEY",
        "default_model": "openai/gpt-oss-20b",
    },
}


class AIError(Exception):
    """Raised when the AI provider is unreachable, rate-limited or returns junk."""


def _provider():
    name = (settings.AI_PROVIDER or "gemini").lower()
    if name not in PROVIDERS:
        raise AIError(f"Unknown AI_PROVIDER '{name}'. Use one of: {', '.join(PROVIDERS)}.")
    return PROVIDERS[name]


def _client():
    cfg = _provider()
    key = getattr(settings, cfg["key_setting"], "")
    if not key:
        raise AIError(f"{cfg['key_setting']} is not set. Add it to your .env file.")
    return OpenAI(api_key=key, base_url=cfg["base_url"], timeout=60, max_retries=2)


def chat(prompt, system=None, max_tokens=2000):
    """Send one prompt, return the reply text."""
    cfg = _provider()
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    try:
        resp = _client().chat.completions.create(
            model=settings.AI_MODEL or cfg["default_model"],
            messages=messages,
            max_tokens=max_tokens,
            temperature=0.3,
        )
    except OpenAIError as exc:
        raise AIError(f"The AI service didn't respond ({exc.__class__.__name__}). Please try again.") from exc
    text = (resp.choices[0].message.content or "").strip()
    if not text:
        raise AIError("The AI returned an empty answer. Please try again.")
    return text


def chat_json(prompt, system=None, max_tokens=2000):
    """Like chat(), but parse the reply as JSON (tolerates ```json fences)."""
    text = chat(prompt, system=system, max_tokens=max_tokens)
    return parse_json(text)


def parse_json(text):
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i != -1], default=-1)
    if start == -1:
        raise AIError("The AI answer wasn't in the expected format. Please try again.")
    try:
        return json.loads(text[start:])
    except json.JSONDecodeError:
        # Trim anything after the last closing bracket and retry once.
        end = max(text.rfind("}"), text.rfind("]"))
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError as exc:
            raise AIError("The AI answer wasn't in the expected format. Please try again.") from exc
