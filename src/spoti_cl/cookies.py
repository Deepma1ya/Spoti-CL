"""Browser cookie sources for yt-dlp's anti-bot checks.

The one-click fix is an automatic retry: when YouTube answers with the
"sign in to confirm you're not a bot" challenge, the download runs again with
cookies pulled from a browser already signed in on this machine.
"""

from __future__ import annotations

import os
from pathlib import Path

BOT_CHECK_MARKERS = ("not a bot", "sign in to confirm", "confirm you're human")
BROWSER_ORDER = ("edge", "chrome", "brave", "chromium", "firefox", "opera", "vivaldi")


def is_bot_check(error: str) -> bool:
    """True when an error is YouTube's interactive sign-in challenge."""
    lowered = error.lower()
    return any(marker in lowered for marker in BOT_CHECK_MARKERS)


def _candidate_paths() -> dict[str, tuple[Path, ...]]:
    home = Path.home()
    if os.name == "nt":
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        roaming = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        profiles = roaming / "Mozilla" / "Firefox" / "Profiles"
        return {
            "edge": (local / "Microsoft" / "Edge" / "User Data",),
            "chrome": (local / "Google" / "Chrome" / "User Data",),
            "brave": (local / "BraveSoftware" / "Brave-Browser" / "User Data",),
            "chromium": (local / "Chromium" / "User Data",),
            "firefox": (profiles,),
            "opera": (roaming / "Opera Software" / "Opera Stable",),
            "vivaldi": (local / "Vivaldi" / "User Data",),
        }
    if os.name == "posix" and os.uname().sysname == "Darwin":  # pragma: no cover
        support = home / "Library" / "Application Support"
        return {
            "chrome": (support / "Google" / "Chrome",),
            "edge": (support / "Microsoft Edge",),
            "brave": (support / "BraveSoftware" / "Brave-Browser",),
            "firefox": (home / "Library" / "Application Support" / "Firefox",),
            "safari": (support / "Safari",),
        }
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    return {
        "chrome": (config / "google-chrome",),
        "chromium": (config / "chromium",),
        "brave": (config / "Brave-Browser",),
        "firefox": (home / ".mozilla" / "firefox",),
        "opera": (config / "opera",),
        "vivaldi": (config / "vivaldi",),
    }


def detect_browsers() -> list[str]:
    """Return browsers with a cookie database present, in preference order."""
    paths = _candidate_paths()
    return [name for name in BROWSER_ORDER if name in paths and any(p.exists() for p in paths[name])]


def browser_candidates(setting: str) -> list[str]:
    """Turn the configured cookie source into an ordered retry list."""
    value = (setting or "").strip().lower()
    if value in ("", "auto"):
        return detect_browsers()
    if value in ("none", "off", "false"):
        return []
    return [value]
