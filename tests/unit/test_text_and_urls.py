"""Text cleaning and URL canonicalization tests."""

from __future__ import annotations

import pytest

from app.models.article import Article
from app.processing.text_cleaner import clean_text, strip_html
from app.processing.url_normalizer import canonicalize_url
from tests.conftest import NOVA_TC_URL, fixture_text, make_article


def test_strip_html_removes_navigation_and_ads_but_keeps_facts():
    text = strip_html(fixture_text("html/article_novaai.html"))
    assert "customer support automation" in text
    assert "$12 million" in text
    assert "Advertisement" not in text
    assert "Subscribe now" not in text
    assert "window.analytics" not in text


def test_clean_text_removes_boilerplate_and_preserves_paragraphs():
    raw = (
        "Header\n\nWe use cookies to improve your experience.\n"
        "Acme raised $12 million in a Series A round led by Vertex Ventures.\n\n"
        "Subscribe to our newsletter for more.\n\n\n\n"
        "The company serves 40 customers.   "
    )
    cleaned = clean_text(raw)
    assert "cookies" not in cleaned
    assert "Subscribe" not in cleaned
    assert "$12 million" in cleaned
    assert "Vertex Ventures" in cleaned
    assert "\n\n" in cleaned


def test_canonicalize_lowercases_host_and_removes_fragment():
    assert canonicalize_url("HTTPS://Example.COM/Path/?q=1#section") == "https://example.com/Path?q=1"


def test_canonicalize_removes_tracking_parameters():
    url = "https://example.com/story?utm_source=x&utm_medium=y&fbclid=z&gclid=q&id=42"
    assert canonicalize_url(url) == "https://example.com/story?id=42"


def test_canonicalize_preserves_meaningful_query_parameters():
    url = "https://example.com/article?p=123&utm_campaign=promo"
    assert canonicalize_url(url) == "https://example.com/article?p=123"


def test_canonicalize_normalizes_trailing_slash_and_root():
    assert canonicalize_url("https://example.com/news/") == "https://example.com/news"
    assert canonicalize_url("https://example.com/") == "https://example.com/"
    assert canonicalize_url("https://example.com/news/index.html") == "https://example.com/news"


def test_canonicalize_removes_default_port():
    assert canonicalize_url("https://example.com:443/news") == "https://example.com/news"


def test_canonicalize_rejects_invalid_urls():
    with pytest.raises(ValueError):
        canonicalize_url("")
    with pytest.raises(ValueError):
        canonicalize_url("ftp://example.com/file")
    with pytest.raises(ValueError):
        canonicalize_url("/relative/path")


def test_article_keeps_original_url_separate_from_canonical():
    article = make_article(url=NOVA_TC_URL)
    assert "utm_source" in article.url
    assert "utm_source" not in article.canonical_url


def test_same_article_with_tracking_variants_has_same_canonical_identifier():
    a = make_article(url=NOVA_TC_URL)
    b = make_article(url="https://techcrunch.com/2026/12/08/novaai-raises-12m-series-a/")
    assert a.canonical_url == b.canonical_url
    assert a.id == b.id
    assert a.url != b.url


def test_article_normalizes_line_endings_and_whitespace():
    article = Article.create(
        title="A title",
        url="https://example.com/a",
        source_name="Test",
        clean_text="Line one  \r\n\r\n\r\nLine two\u00a0end",
    )
    assert article.clean_text == "Line one\n\nLine two end"
