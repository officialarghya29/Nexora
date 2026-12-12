"""Similarity, deduplication and story clustering tests."""

from __future__ import annotations

from app.processing.deduplicator import (
    DedupConfig,
    cluster_articles,
    dedup_statistics,
    event_signature,
)
from app.processing.similarity import text_similarity, title_similarity, tokenize
from tests.conftest import (
    HELIO_TEXT,
    HELIO_URL,
    NOVA_TC_URL,
    NOVA_TEXT,
    make_article,
)

BRIGHTLINE_TEXT = (
    "Brightline Analytics, a data observability startup, has raised $40 million in Series B "
    "funding. The round was led by Meridian Growth Partners, with participation from Signal Peak "
    "Ventures. Brightline plans to use the funding to double its sales team and expand into Asia."
)


def test_singularizer_keeps_common_word_forms_together():
    assert tokenize("raise raises") == ["raise", "raise"]
    assert tokenize("announce announces") == ["announce", "announce"]
    assert tokenize("box boxes") == ["box", "box"]
    assert tokenize("business businesses") == ["business", "business"]


def test_title_similarity_scores_identical_and_unrelated_titles():
    assert title_similarity("NovaAI raises $12M Series A", "NovaAI raises $12M Series A") == 1.0
    assert title_similarity("NovaAI raises $12M Series A", "Our favourite coffee gadgets") < 0.2


def test_text_similarity_scores_identical_and_unrelated_texts():
    assert text_similarity(NOVA_TEXT, NOVA_TEXT) > 0.99
    assert text_similarity(NOVA_TEXT, BRIGHTLINE_TEXT) < 0.5


def test_event_signature_extracts_keywords_and_numbers():
    keywords, numbers = event_signature("NovaAI raises $12 million in Series A funding")
    assert "raises" in keywords
    assert "funding" in keywords
    assert any("12" in number for number in numbers)


def test_exact_tracking_urls_merge_into_one_cluster():
    first = make_article(url=NOVA_TC_URL)
    second = make_article(url=NOVA_TC_URL + "&utm_content=variant")
    clusters = cluster_articles([first, second])
    assert len(clusters) == 1
    assert len(clusters[0].articles) == 2
    assert len(clusters[0].source_urls) == 2
    assert clusters[0].merge_evidence
    assert clusters[0].merge_evidence[0].method == "canonical_url"


def test_identical_content_from_different_urls_merges_by_fingerprint():
    first = make_article(url="https://source-a.example.com/novaai")
    second = make_article(url="https://source-b.example.com/novaai")
    clusters = cluster_articles([first, second])
    assert len(clusters) == 1
    methods = {evidence.method for evidence in clusters[0].merge_evidence}
    assert "content_hash" in methods


def test_similar_reporting_of_same_event_merges():
    first = make_article(
        title="NovaAI raises $12M Series A to expand its enterprise AI platform",
        url=NOVA_TC_URL,
    )
    second = make_article(
        title="NovaAI raises $12M in Series A to expand enterprise AI platform",
        url="https://venturebeat.com/business/novaai-series-a/",
        source_name="VentureBeat",
        text=NOVA_TEXT,
    )
    clusters = cluster_articles([first, second])
    assert len(clusters) == 1
    assert clusters[0].merge_evidence


def test_similar_but_unrelated_stories_remain_separate():
    nova = make_article(url="https://techcrunch.com/2026/12/08/novaai-raises-12m-series-a/")
    brightline = make_article(
        title="Brightline Analytics raises $40M Series B to scale data observability platform",
        url="https://venturebeat.com/business/brightline-analytics-series-b/",
        text=BRIGHTLINE_TEXT,
        source_name="VentureBeat",
    )
    clusters = cluster_articles([nova, brightline])
    assert len(clusters) == 2
    titles = {cluster.primary_title for cluster in clusters}
    assert "NovaAI raises $12M Series A" in titles
    assert any("Brightline" in title for title in titles)


def test_same_company_different_events_remain_separate():
    funding = make_article(url=NOVA_TC_URL)
    appointment = make_article(
        title="NovaAI appoints Daniel Ortiz as chief revenue officer",
        url=HELIO_URL,
        text=(
            "NovaAI has appointed Daniel Ortiz as chief revenue officer. Ortiz previously led "
            "sales at Northstar Systems and will manage the company's enterprise sales team. "
            "The appointment follows the company's Series A funding round earlier this year."
        ),
        source_name="Other Source",
    )
    clusters = cluster_articles([funding, appointment])
    assert len(clusters) == 2


def test_cluster_output_is_deterministic():
    articles = [
        make_article(url=NOVA_TC_URL),
        make_article(url=HELIO_URL, title="Helio Robotics names a CTO", text=HELIO_TEXT),
    ]
    first = [cluster.cluster_id for cluster in cluster_articles(articles)]
    second = [cluster.cluster_id for cluster in cluster_articles(articles)]
    assert first == second


def test_dedup_statistics_counts_merges():
    articles = [make_article(url=NOVA_TC_URL), make_article(url=NOVA_TC_URL + "&utm_source=x")]
    clusters = cluster_articles(articles)
    stats = dedup_statistics(articles, clusters)
    assert stats == {"articles_in": 2, "clusters_out": 1, "duplicates_merged": 1}


def test_custom_config_is_accepted():
    article = make_article()
    clusters = cluster_articles([article], DedupConfig(title_threshold=0.5, text_threshold=0.5))
    assert len(clusters) == 1


def test_empty_input_returns_no_clusters():
    assert cluster_articles([]) == []
