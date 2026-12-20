"""Per-user hourly limit on AI requests, so one account can't use up the free API quota."""
from django.conf import settings
from django.core.cache import cache

from .client import AIError


def use_ai(user, cost=1):
    """Count `cost` AI requests for this user in the current hour. Raises AIError over the limit."""
    limit = getattr(settings, "AI_HOURLY_LIMIT", 40)
    if not limit:
        return
    key = f"ai-usage:{user.pk}"
    used = cache.get(key, 0)
    if used + cost > limit:
        raise AIError("You've reached this hour's limit for AI requests. Take a short break and try again later.")
    if used:
        cache.incr(key, cost)
    else:
        cache.set(key, cost, 3600)
