"""Video suggestions for concepts a student got wrong.

Without a key, we link to a YouTube search for the concept (always works, costs nothing).
With YOUTUBE_API_KEY set (free YouTube Data API v3 key), we fetch real video titles once
per question and cache them on the Question.
"""
import json
import logging
from urllib.error import URLError
from urllib.parse import quote_plus, urlencode
from urllib.request import urlopen

from django.conf import settings

logger = logging.getLogger(__name__)
API_URL = "https://www.googleapis.com/youtube/v3/search"


def search_url(query):
    return "https://www.youtube.com/results?search_query=" + quote_plus(query)


def fetch_videos(query, max_results=2):
    """Return [{"title", "url", "channel"}] from the YouTube API, or [] if unavailable."""
    key = getattr(settings, "YOUTUBE_API_KEY", "")
    if not key or not query:
        return []
    params = urlencode({"part": "snippet", "q": query, "type": "video", "maxResults": max_results,
                        "relevanceLanguage": "en", "safeSearch": "strict", "key": key})
    try:
        with urlopen(f"{API_URL}?{params}", timeout=5) as resp:
            data = json.load(resp)
    except (URLError, TimeoutError, ValueError) as exc:
        logger.warning("YouTube lookup failed: %s", exc)
        return []
    videos = []
    for item in data.get("items", []):
        vid = (item.get("id") or {}).get("videoId")
        snip = item.get("snippet") or {}
        if vid:
            videos.append({"title": snip.get("title", "Video"), "channel": snip.get("channelTitle", ""),
                           "url": f"https://www.youtube.com/watch?v={vid}"})
    return videos


def videos_for(question, topic=""):
    """Cached videos for a question, fetching them the first time if a key is configured."""
    query = question.video_query or f"{topic} {question.question_text}"[:100]
    if not question.videos and getattr(settings, "YOUTUBE_API_KEY", ""):
        found = fetch_videos(query)
        if found:
            question.videos = found
            question.save(update_fields=["videos"])
    return {"query": query, "search_url": search_url(query), "videos": question.videos}
