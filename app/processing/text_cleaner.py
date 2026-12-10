"""HTML-to-text cleaning and normalization.

Cleaning removes page chrome without destroying numbers, names or paragraphs,
because those are exactly the facts the verifier later checks.
"""

from __future__ import annotations

import html as html_module
import re
import unicodedata

from bs4 import BeautifulSoup

BOILERPLATE_TAGS = (
    "script", "style", "noscript", "nav", "footer", "aside", "form", "iframe",
    "header", "svg", "button", "menu", "dialog",
)

_CHROME_SELECTORS = (
    "[role=navigation]", "[role=banner]", "[role=contentinfo]",
    ".advertisement", ".ad", ".ads", ".advert", ".promo", ".newsletter",
    ".cookie-banner", ".cookies", ".subscribe", ".subscription", ".social-share",
    ".related-articles", ".comments", ".sidebar", ".nav", ".navbar", ".menu",
)

_BOILERPLATE_LINE_PATTERNS = (
    re.compile(r"^(subscribe|sign up)\b.*", re.IGNORECASE),
    re.compile(r"^(advertisement|sponsored)\s*$", re.IGNORECASE),
    re.compile(r"^(cookie|we use cookies)\b.*", re.IGNORECASE),
    re.compile(r"^(share|tweet|email) (this|on)\b.*", re.IGNORECASE),
    re.compile(r"^(read more|related|all rights reserved)\b.*", re.IGNORECASE),
)

_WHITESPACE_RE = re.compile(r"[ \t\f\v]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def _normalize_unicode(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    return (
        text.replace("\xa0", " ")
        .replace("\u200b", "")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )


def strip_html(raw_html: str, *, prefer_main: bool = True) -> str:
    """Convert HTML into clean text, dropping navigation, ads and boilerplate."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "lxml")

    for tag in soup(BOILERPLATE_TAGS):
        tag.decompose()
    for selector in _CHROME_SELECTORS:
        for element in soup.select(selector):
            element.decompose()

    root = soup
    if prefer_main:
        candidate = soup.find("article") or soup.find("main")
        if candidate is not None and len(candidate.get_text(" ", strip=True)) >= 120:
            root = candidate

    text = root.get_text("\n", strip=True)
    return clean_text(text)


def clean_text(text: str, *, drop_boilerplate_lines: bool = True) -> str:
    """Normalize extracted text and remove obvious boilerplate lines."""
    if not text:
        return ""
    text = _normalize_unicode(html_module.unescape(text))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for raw_line in text.split("\n"):
        line = _WHITESPACE_RE.sub(" ", raw_line).strip()
        if not line:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        if drop_boilerplate_lines and any(p.match(line) for p in _BOILERPLATE_LINE_PATTERNS):
            continue
        lines.append(line)
    cleaned = "\n".join(lines).strip()
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned)
    return cleaned


def normalize_title(title: str) -> str:
    title = _normalize_unicode(html_module.unescape(title or ""))
    title = _WHITESPACE_RE.sub(" ", title).strip()
    return title


def truncate_text(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rsplit(" ", 1)[0] + "…"


def word_count(text: str) -> int:
    return len(re.findall(r"\b\w+\b", text or ""))
