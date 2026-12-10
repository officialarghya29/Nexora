"""Explainable, multi-stage deduplication and event-aware story clustering."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.models.article import Article
from app.models.story import MergeEvidence, StoryCluster
from app.processing.similarity import text_similarity, title_similarity

EVENT_KEYWORDS = frozenset(
    """
    raise raises raised raising funding fund funds round seed pre-seed series acquires acquired
    acquisition acquires merge merger appoints appointed appoints names named hires hired hiring
    joins joined launches launched launch unveils unveil partners partnership ipo layoffs layoff
    expansion expands opens opening invests investment backs backed
    """.split()
)

_NUMBER_RE = re.compile(
    r"\$?\d[\d,.]*\s?(?:million|billion|thousand|m|bn|b|k)?",
    re.IGNORECASE,
)


@dataclass
class DedupConfig:
    title_threshold: float = 0.82
    text_threshold: float = 0.72
    strong_title_threshold: float = 0.93
    event_text_threshold: float = 0.55


@dataclass
class _Group:
    articles: list[Article]
    evidence: list[MergeEvidence] = field(default_factory=list)

    @property
    def primary(self) -> Article:
        return max(self.articles, key=lambda article: len(article.clean_text))


def event_signature(text: str) -> tuple[set[str], set[str]]:
    """Extract event-type keywords and numeric tokens from text."""
    lowered = (text or "").lower()
    keywords = {word for word in EVENT_KEYWORDS if re.search(rf"\b{re.escape(word)}\b", lowered)}
    numbers = {
        re.sub(r"\s+", "", match.group(0).lower())
        for match in _NUMBER_RE.finditer(lowered)
        if any(char.isdigit() for char in match.group(0))
    }
    return keywords, numbers


def _find(parent: list[int], index: int) -> int:
    while parent[index] != index:
        parent[index] = parent[parent[index]]
        index = parent[index]
    return index


def _union(parent: list[int], left: int, right: int) -> None:
    root_left, root_right = _find(parent, left), _find(parent, right)
    if root_left != root_right:
        parent[root_right] = root_left


def _exact_groups(articles: list[Article]) -> list[_Group]:
    """Stage 1 & 2: canonical URL identity and content fingerprint identity."""
    parent = list(range(len(articles)))
    url_first: dict[str, int] = {}
    hash_first: dict[str, int] = {}

    for index, article in enumerate(articles):
        if article.canonical_url in url_first:
            _union(parent, url_first[article.canonical_url], index)
        else:
            url_first[article.canonical_url] = index
        if article.content_hash in hash_first:
            _union(parent, hash_first[article.content_hash], index)
        else:
            hash_first[article.content_hash] = index

    grouped: dict[int, list[Article]] = {}
    for index, article in enumerate(articles):
        grouped.setdefault(_find(parent, index), []).append(article)

    groups: list[_Group] = []
    for members in grouped.values():
        group = _Group(articles=members)
        if len(members) > 1:
            methods: list[str] = []
            if len({a.canonical_url for a in members}) < len(members):
                methods.append("canonical_url")
            if len({a.content_hash for a in members}) < len(members):
                methods.append("content_hash")
            for method in methods or ["canonical_url"]:
                group.evidence.append(
                    MergeEvidence(
                        method=method,  # type: ignore[arg-type]
                        article_ids=[article.id for article in members],
                        similarity=1.0,
                        explanation=f"Exact {method.replace('_', ' ')} match across {len(members)} articles.",
                    )
                )
        groups.append(group)
    return groups


def _fuzzy_merge(
    groups: list[_Group],
    config: DedupConfig,
) -> list[_Group]:
    """Stages 3-5: title/text similarity and event-aware gating.

    Comparisons are always against the cluster representative, never chained
    article-to-article, to avoid runaway transitive clustering.
    """
    ordered = sorted(groups, key=lambda group: len(group.primary.clean_text), reverse=True)
    clusters: list[_Group] = []

    for group in ordered:
        best_cluster: _Group | None = None
        best_method = ""
        best_title_score = 0.0
        best_text_score = 0.0
        best_rank = -1.0
        primary = group.primary
        for cluster in clusters:
            candidate = cluster.primary
            title_score = title_similarity(primary.title, candidate.title)
            if title_score < 0.40:
                continue
            text_score = text_similarity(primary.clean_text, candidate.clean_text)

            method: str | None = None
            if title_score >= config.title_threshold and text_score >= config.text_threshold:
                method = "text_similarity"
            elif title_score >= config.strong_title_threshold:
                method = "title_similarity"
            else:
                keywords_a, numbers_a = event_signature(primary.title + " " + primary.clean_text[:400])
                keywords_b, numbers_b = event_signature(candidate.title + " " + candidate.clean_text[:400])
                shared_keywords = keywords_a & keywords_b
                shared_numbers = numbers_a & numbers_b
                if (
                    text_score >= config.event_text_threshold
                    and shared_keywords
                    and (shared_numbers or title_score >= 0.60)
                ):
                    method = "event_signature"

            if method is None:
                continue
            method_priority = {"text_similarity": 2, "title_similarity": 1, "event_signature": 0}[method]
            rank = method_priority * 10 + text_score + title_score
            if rank > best_rank:
                best_rank = rank
                best_cluster = cluster
                best_method = method
                best_title_score = title_score
                best_text_score = text_score

        if best_cluster is None:
            clusters.append(group)
            continue

        explanation = (
            f"Merged '{primary.title}' with existing cluster '{best_cluster.primary.title}' "
            f"(method={best_method}, title_similarity={best_title_score:.2f}, "
            f"text_similarity={best_text_score:.2f})."
        )
        best_cluster.articles.extend(group.articles)
        best_cluster.evidence.extend(group.evidence)
        best_cluster.evidence.append(
            MergeEvidence(
                method=best_method,  # type: ignore[arg-type]
                article_ids=[article.id for article in [best_cluster.primary, primary]],
                similarity=round(max(best_title_score, best_text_score), 4),
                explanation=explanation,
            )
        )
    return clusters


def cluster_articles(
    articles: list[Article],
    config: DedupConfig | None = None,
) -> list[StoryCluster]:
    """Group articles into explainable story clusters."""
    config = config or DedupConfig()
    if not articles:
        return []

    exact = _exact_groups(articles)
    merged = _fuzzy_merge(exact, config)

    clusters = [
        StoryCluster.create(group.articles, merge_evidence=group.evidence) for group in merged
    ]
    clusters.sort(
        key=lambda cluster: (
            cluster.published_at.timestamp() if cluster.published_at else 0.0,
            cluster.cluster_id,
        ),
        reverse=True,
    )
    return clusters


def dedup_statistics(articles: list[Article], clusters: list[StoryCluster]) -> dict[str, int]:
    return {
        "articles_in": len(articles),
        "clusters_out": len(clusters),
        "duplicates_merged": max(len(articles) - len(clusters), 0),
    }
