"""Background check for a newer GitHub release."""


from scrapescout import __version__

_update_cache = {"checked": False, "latest": None}


def _check_for_updates():
    """Check GitHub releases API for a newer version. Non-blocking, fails silently."""
    if _update_cache["checked"]:
        return _update_cache["latest"]

    _update_cache["checked"] = True

    try:
        import requests as _req
        resp = _req.get(
            "https://api.github.com/repos/ayushks1ngh/ScrapeScout/releases/latest",
            headers={"Accept": "application/vnd.github.v3+json"},
            timeout=3,
        )
        if resp.status_code != 200:
            return None

        data = resp.json()
        tag = data.get("tag_name", "")
        latest = tag.lstrip("v").strip()
        if not latest:
            return None

        def _ver(s):
            try:
                return tuple(int(x) for x in s.split("."))
            except (ValueError, AttributeError):
                return (0,)

        if _ver(latest) > _ver(__version__):
            _update_cache["latest"] = latest
            return latest

    except Exception:
        pass

    return None


def _start_update_check():
    """Fire off the update check in a background thread so it doesn't block startup."""
    import threading
    t = threading.Thread(target=_check_for_updates, daemon=True)
    t.start()
    return t


