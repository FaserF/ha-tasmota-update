"""Release notes normalization helpers for Tasmota GitHub releases."""

from __future__ import annotations

import re

GITHUB_RAW_BASE_URL = "https://raw.githubusercontent.com/arendst/Tasmota"

_PICTURE_BLOCK_RE = re.compile(
    r"<picture\b[^>]*>(.*?)</picture>", re.IGNORECASE | re.DOTALL
)
_IMG_TAG_RE = re.compile(r"<img\b([^>]*)>", re.IGNORECASE | re.DOTALL)
_ATTR_SRC_RE = re.compile(r"""\bsrc=["']([^"']+)["']""", re.IGNORECASE)
_ATTR_ALT_RE = re.compile(r"""\balt=["']([^"']*)["']""", re.IGNORECASE)
_MD_IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")


def resolve_release_asset_url(url: str, tag: str) -> str:
    """Resolve a relative GitHub asset URL to raw.githubusercontent.com."""
    cleaned = url.strip()
    if not cleaned or cleaned.startswith(("http://", "https://", "data:", "//")):
        return cleaned
    rel_path = cleaned.lstrip("./").lstrip("/")
    return f"{GITHUB_RAW_BASE_URL}/{tag}/{rel_path}"


def normalize_release_notes(notes: str, tag: str) -> str:
    """Rewrite relative image URLs and <picture> tags for HA Markdown rendering."""
    if not notes or not tag:
        return notes

    def _replace_picture(match: re.Match[str]) -> str:
        inner = match.group(1)
        img_match = _IMG_TAG_RE.search(inner)
        if not img_match:
            return ""
        attrs = img_match.group(1)
        src_match = _ATTR_SRC_RE.search(attrs)
        if not src_match:
            return ""
        alt_match = _ATTR_ALT_RE.search(attrs)
        alt = alt_match.group(1) if alt_match else "Logo"
        src = resolve_release_asset_url(src_match.group(1), tag)
        return f"![{alt}]({src})"

    def _replace_img(match: re.Match[str]) -> str:
        attrs = match.group(1)
        src_match = _ATTR_SRC_RE.search(attrs)
        if not src_match:
            return match.group(0)
        alt_match = _ATTR_ALT_RE.search(attrs)
        alt = alt_match.group(1) if alt_match else ""
        src = resolve_release_asset_url(src_match.group(1), tag)
        return f"![{alt}]({src})"

    def _replace_md_img(match: re.Match[str]) -> str:
        alt, raw_url = match.group(1), match.group(2)
        return f"![{alt}]({resolve_release_asset_url(raw_url, tag)})"

    normalized = _PICTURE_BLOCK_RE.sub(_replace_picture, notes)
    normalized = _IMG_TAG_RE.sub(_replace_img, normalized)
    return _MD_IMG_RE.sub(_replace_md_img, normalized)


def build_release_summary(release_notes: str, max_length: int = 250) -> str:
    """Create a clean text summary skipping leading standalone image lines."""
    if not release_notes:
        return ""
    normalized = release_notes.replace("\r\n", "\n")
    paragraphs = [
        p.strip()
        for p in normalized.split("\n\n")
        if p.strip() and not _MD_IMG_RE.fullmatch(p.strip())
    ]
    first_para = paragraphs[0] if paragraphs else ""
    summary = (
        first_para[:max_length] + "..." if len(first_para) > max_length else first_para
    )
    return re.sub(r"[#*`]", "", summary).strip()
