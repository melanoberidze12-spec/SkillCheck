"""Thin wrapper around OpenAI-compatible chat APIs.

Gemini and Groq both expose an OpenAI-compatible endpoint, so one client
works for both. Switch provider with AI_PROVIDER in .env.
"""
import json
import logging
import re

from django.conf import settings
from openai import BadRequestError, OpenAI, OpenAIError

logger = logging.getLogger(__name__)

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


def _providers_in_order():
    """Primary provider first, then any other provider that has a key (automatic fallback)."""
    primary = (settings.AI_PROVIDER or "gemini").lower()
    if primary not in PROVIDERS:
        raise AIError(f"Unknown AI_PROVIDER '{primary}'. Use one of: {', '.join(PROVIDERS)}.")
    order = [primary] + [p for p in PROVIDERS if p != primary]
    usable = [p for p in order if getattr(settings, PROVIDERS[p]["key_setting"], "")]
    if not usable:
        raise AIError(f"{PROVIDERS[primary]['key_setting']} is not set. Add it to your .env file.")
    return usable


def _call(name, messages, max_tokens, json_mode=False):
    cfg = PROVIDERS[name]
    client = OpenAI(api_key=getattr(settings, cfg["key_setting"]), base_url=cfg["base_url"],
                    timeout=90, max_retries=1)
    # AI_MODEL only applies to the primary provider; fallbacks use their default model.
    model = settings.AI_MODEL if (settings.AI_MODEL and name == settings.AI_PROVIDER.lower()) else cfg["default_model"]
    base = dict(model=model, messages=messages, max_tokens=max_tokens, temperature=0.3)
    # Both default models "think" before answering, and thinking shares the token budget with the
    # answer. Low reasoning effort keeps room for the JSON; json_mode asks for valid JSON only.
    extra = {"reasoning_effort": "low"}
    if json_mode:
        extra["response_format"] = {"type": "json_object"}
    try:
        resp = client.chat.completions.create(**base, **extra)
    except BadRequestError:
        # Some models don't accept these options; ask again without them.
        resp = client.chat.completions.create(**base)
    choice = resp.choices[0]
    if choice.finish_reason == "length":
        logger.warning("AI provider %s stopped early: hit the %s token limit", name, max_tokens)
    return (choice.message.content or "").strip()


def chat(prompt, system=None, max_tokens=4000, json_mode=False, parse=None, only=None):
    """Send one prompt and return the reply, falling back to the next provider on failure.

    prompt is text, or a list of OpenAI-style content parts (text and images).
    If parse is given, it is applied to the reply; a reply it can't parse counts as a failure,
    so the next provider is tried (and the primary once more with a bigger budget).
    only: restrict to these providers (e.g. ["gemini"] for reading photos).
    """
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    last_error = None
    providers = _providers_in_order()
    if only:
        providers = [p for p in only if getattr(settings, PROVIDERS[p]["key_setting"], "")]
        if not providers:
            raise AIError("Reading photos needs a Gemini API key. Add GEMINI_API_KEY to your .env file.")
    attempts = [(p, max_tokens) for p in providers] + [(providers[0], max_tokens * 2)]
    for name, budget in attempts:
        try:
            text = _call(name, messages, budget, json_mode=json_mode)
        except OpenAIError as exc:
            logger.warning("AI provider %s failed: %s", name, exc.__class__.__name__)
            last_error = exc
            continue
        if not text:
            logger.warning("AI provider %s returned an empty reply", name)
            continue
        if parse is None:
            return text
        try:
            return parse(text)
        except AIError as exc:
            logger.warning("AI provider %s reply was not valid JSON (%d chars): %.200s", name, len(text), text)
            last_error = exc
    if isinstance(last_error, AIError):
        raise AIError("The AI answer wasn't in the expected format. Please try again.") from last_error
    raise AIError("The AI service is busy or unreachable right now. Please try again in a minute.") from last_error


def chat_json(prompt, system=None, max_tokens=4000, only=None):
    """Like chat(), but returns the reply parsed as JSON (tolerates ```json fences)."""
    return chat(prompt, system=system, max_tokens=max_tokens, json_mode=True, parse=parse_json, only=only)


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
