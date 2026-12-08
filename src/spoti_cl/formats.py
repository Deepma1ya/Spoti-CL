"""The download formats offered by the CLI and the Ctrl+P preference menu."""

from __future__ import annotations

FORMATS: tuple[str, ...] = ("best", "mp3", "flac", "opus", "m4a", "aac", "wav")

FORMAT_LABELS: dict[str, str] = {
    "best": "best · keep the source container, no re-encode",
    "mp3": "mp3 · 320 kbps by default",
    "flac": "flac · lossless",
    "opus": "opus · compact and lossy",
    "m4a": "m4a · AAC in an MP4 container",
    "aac": "aac · raw AAC stream",
    "wav": "wav · uncompressed PCM",
}


def format_label(fmt: str) -> str:
    """Describe a format, falling back to its plain name."""
    return FORMAT_LABELS.get(fmt, fmt)
