"""
Social media profile scrapers.

Supported platforms:
    - Instagram
    - TikTok
    - LinkedIn (requires cookie)
    - GitHub
    - YouTube
    - Twitch
    - Linktree (+ Stan, etc.)
    - Pinterest
    - Bluesky
    - X (through Agent Reach, with the user's own login)
"""

from importlib import import_module

# Loaded on first use: helpers in this package are also needed by scrapescout.healing, which scrapers import.
_SCRAPERS = {
    "scrape_instagram": ("instagram", "scrape_profile_no_login"),
    "scrape_tiktok": ("tiktok", "scrape_tiktok_profile"),
    "scrape_linkedin": ("linkedin", "scrape_linkedin_profile"),
    "scrape_github": ("github", "scrape_profile"),
    "scrape_youtube": ("youtube", "scrape_channel"),
    "scrape_twitch": ("twitch", "scrape_profile"),
    "scrape_linktree": ("linktree", "scrape_linktree"),
    "scrape_linkbio": ("linktree", "scrape_all"),
    "scrape_pinterest": ("pinterest", "scrape_profile"),
    "scrape_bluesky": ("bluesky", "scrape_profile"),
}

__all__ = list(_SCRAPERS)


def __getattr__(name: str):
    if name not in _SCRAPERS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module, function = _SCRAPERS[name]
    return getattr(import_module(f".{module}", __name__), function)
