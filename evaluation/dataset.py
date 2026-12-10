"""Small hand-labeled evaluation dataset for clustering, verification and extraction.

The content is synthetic and clearly labeled. It is a regression benchmark for pipeline
behavior, not a claim about real-world model accuracy.
"""

from __future__ import annotations

NOVA_TC = "https://techcrunch.com/2026/12/08/novaai-raises-12m-series-a/?utm_source=rss"
NOVA_VB = "https://venturebeat.com/business/novaai-series-a/?utm_campaign=daily"
NOVA_COPY = "https://syndication.example.com/novaai-series-a"
HELIO_TC = "https://techcrunch.com/2026/12/09/helio-robotics-appoints-mira-chen-cto/"
HELIO_WIRE = "https://techwire.example.com/helio-robotics-mira-chen"
LATTICE = "https://techcrunch.com/2026/12/09/lattice-labs-hiring-engineers/"
BRIGHTLINE = "https://venturebeat.com/business/brightline-analytics-series-b/"
NOVA_CRO = "https://techcrunch.com/2026/12/10/novaai-appoints-daniel-ortiz-cro/"
COFFEE = "https://techcrunch.com/2026/12/07/coffee-brewing-gadgets/"
PULSE = "https://pulsegrid.example.com/2026/12/pulsegrid-seed"
PULSE_NEWS = "https://techwire.example.com/pulsegrid-seed-round"

NOVA_TEXT = (
    "NovaAI, a startup building an enterprise AI platform for customer support automation, "
    "has raised $12 million in Series A funding. The round was led by Vertex Ventures, with "
    "participation from BrightPath Capital. The company plans to use the capital to expand its "
    "engineering team and open an office in Austin. NovaAI was founded in 2023 and serves more "
    "than 40 enterprise customers."
)
HELIO_TEXT = (
    "Helio Robotics, a warehouse automation startup, has appointed Mira Chen as its chief "
    "technology officer. Chen previously served as vice president of engineering at Northstar "
    "Systems, where she led the robotics platform team. She will oversee Helio's engineering "
    "organisation and product roadmap."
)
LATTICE_TEXT = (
    "Lattice Labs, a Series B developer tooling company, is hiring 25 engineers across platform, "
    "infrastructure and machine learning roles. The company builds a developer platform for data "
    "pipelines and plans to expand into Europe over the next two quarters."
)
BRIGHTLINE_TEXT = (
    "Brightline Analytics, a data observability startup, has raised $40 million in Series B "
    "funding. The round was led by Meridian Growth Partners, with participation from Signal Peak "
    "Ventures. Brightline plans to double its sales team and expand into Asia."
)
NOVA_CRO_TEXT = (
    "NovaAI has appointed Daniel Ortiz as chief revenue officer. Ortiz previously led enterprise "
    "sales at Northstar Systems and will manage NovaAI's sales organisation. The appointment "
    "follows the company's Series A funding round earlier this year."
)
COFFEE_TEXT = (
    "We tested espresso machines, pour-over kettles and grinders in search of the best cup of "
    "coffee. This guide covers flavour, price and ease of cleaning for home baristas."
)
PULSE_TEXT = (
    "PulseGrid, a climate tech startup building grid management software, has closed an $8 "
    "million seed round led by Arc Ventures. The company will use the funding to hire power "
    "systems engineers and expand its utility customer base across North America."
)

# Each article carries the ground-truth event label used for pairwise clustering metrics.
CLUSTER_ARTICLES: list[dict] = [
    {
        "event": "novaai_funding",
        "title": "NovaAI raises $12M Series A to expand its enterprise AI platform",
        "url": NOVA_TC,
        "source_name": "TechCrunch",
        "text": NOVA_TEXT,
    },
    {
        "event": "novaai_funding",
        "title": "NovaAI raises $12M in Series A to expand enterprise AI platform",
        "url": NOVA_VB,
        "source_name": "VentureBeat",
        "text": NOVA_TEXT.replace("The company was founded in 2023 and serves more than 40 enterprise customers.", "NovaAI serves more than 40 enterprise customers."),
    },
    {
        "event": "novaai_funding",
        "title": "NovaAI raises $12M Series A to expand its enterprise AI platform",
        "url": NOVA_COPY,
        "source_name": "Syndicated Copy",
        "text": NOVA_TEXT,
    },
    {
        "event": "helio_cto",
        "title": "Helio Robotics appoints Mira Chen as chief technology officer",
        "url": HELIO_TC,
        "source_name": "TechCrunch",
        "text": HELIO_TEXT,
    },
    {
        "event": "helio_cto",
        "title": "Helio Robotics appoints Mira Chen as chief technology officer",
        "url": HELIO_WIRE,
        "source_name": "TechWire",
        "text": HELIO_TEXT.replace("She will oversee", "Mira Chen will oversee"),
    },
    {
        "event": "lattice_hiring",
        "title": "Lattice Labs is hiring 25 engineers to build its developer platform",
        "url": LATTICE,
        "source_name": "TechCrunch",
        "text": LATTICE_TEXT,
    },
    {
        "event": "brightline_funding",
        "title": "Brightline Analytics raises $40M Series B to scale data observability platform",
        "url": BRIGHTLINE,
        "source_name": "VentureBeat",
        "text": BRIGHTLINE_TEXT,
    },
    {
        "event": "novaai_cro",
        "title": "NovaAI appoints Daniel Ortiz as chief revenue officer",
        "url": NOVA_CRO,
        "source_name": "TechCrunch",
        "text": NOVA_CRO_TEXT,
    },
    {
        "event": "coffee_lifestyle",
        "title": "Our favourite coffee brewing gadgets of the year",
        "url": COFFEE,
        "source_name": "TechCrunch",
        "text": COFFEE_TEXT,
    },
    {
        "event": "pulsegrid_seed",
        "title": "PulseGrid closes $8M seed round to modernise grid software",
        "url": PULSE,
        "source_name": "PulseGrid News",
        "text": PULSE_TEXT,
    },
    {
        "event": "pulsegrid_seed",
        "title": "PulseGrid raises $8M seed to modernise grid software",
        "url": PULSE_NEWS,
        "source_name": "TechWire",
        "text": PULSE_TEXT.replace("has closed", "has raised"),
    },
]

# ---------------------------------------------------------------------------
# Verification cases: story payload + source articles + expected outcome.
# ---------------------------------------------------------------------------
VERIFICATION_CASES: list[dict] = [
    {
        "name": "supported fundraising",
        "story": {
            "category": "fundraising",
            "headline": "NovaAI raises $12M Series A",
            "summary": "NovaAI raised $12M in Series A funding led by Vertex Ventures.",
            "source_urls": [NOVA_TC],
            "company": "NovaAI",
            "round": "Series A",
            "amount": "$12M",
            "investors": ["Vertex Ventures", "BrightPath Capital"],
        },
        "articles": [("TechCrunch", NOVA_TC, NOVA_TEXT)],
        "expected_status": "verified",
        "expected_review": False,
    },
    {
        "name": "fabricated amount",
        "story": {
            "category": "fundraising",
            "headline": "NovaAI raises $99M Series A",
            "summary": "NovaAI raised $99 million.",
            "source_urls": [NOVA_TC],
            "company": "NovaAI",
            "round": "Series A",
            "amount": "$99M",
            "investors": ["Vertex Ventures"],
        },
        "articles": [("TechCrunch", NOVA_TC, NOVA_TEXT)],
        "expected_status": "partially_verified",
        "expected_review": True,
    },
    {
        "name": "fabricated investor",
        "story": {
            "category": "fundraising",
            "headline": "NovaAI raises $12M Series A",
            "summary": "NovaAI raised $12M in Series A funding.",
            "source_urls": [NOVA_TC],
            "company": "NovaAI",
            "round": "Series A",
            "amount": "$12M",
            "investors": ["Vertex Ventures", "Ghost Capital"],
        },
        "articles": [("TechCrunch", NOVA_TC, NOVA_TEXT)],
        "expected_status": "partially_verified",
        "expected_review": True,
    },
    {
        "name": "conflicting amounts",
        "story": {
            "category": "fundraising",
            "headline": "NovaAI raises $12M Series A",
            "summary": "NovaAI raised $12M in Series A funding.",
            "source_urls": [NOVA_TC, NOVA_VB],
            "company": "NovaAI",
            "round": "Series A",
            "amount": "$12M",
            "investors": ["Vertex Ventures"],
        },
        "articles": [
            ("TechCrunch", NOVA_TC, NOVA_TEXT),
            ("VentureBeat", NOVA_VB, NOVA_TEXT.replace("$12 million", "$15 million")),
        ],
        "expected_status": "conflicting",
        "expected_review": True,
    },
    {
        "name": "funding stage mismatch",
        "story": {
            "category": "startups_hiring",
            "headline": "Lattice Labs is hiring engineers",
            "summary": "Lattice Labs is hiring 25 engineers.",
            "source_urls": [LATTICE],
            "company": "Lattice Labs",
            "stage": "Series C",
            "notable_roles": ["platform engineer", "infrastructure engineer"],
            "apply_or_source_url": LATTICE,
        },
        "articles": [("TechCrunch", LATTICE, LATTICE_TEXT)],
        "expected_status": "partially_verified",
        "expected_review": True,
    },
    {
        "name": "supported hiring",
        "story": {
            "category": "startups_hiring",
            "headline": "Lattice Labs is hiring engineers",
            "summary": "Lattice Labs is hiring 25 engineers across platform and infrastructure.",
            "source_urls": [LATTICE],
            "company": "Lattice Labs",
            "stage": "Series B",
            "notable_roles": ["platform engineer", "infrastructure engineer"],
            "apply_or_source_url": LATTICE,
        },
        "articles": [("TechCrunch", LATTICE, LATTICE_TEXT)],
        "expected_status": "verified",
        "expected_review": False,
    },
    {
        "name": "supported leadership move",
        "story": {
            "category": "talent_leadership",
            "headline": "Helio Robotics appoints Mira Chen as CTO",
            "summary": "Mira Chen joined Helio Robotics as chief technology officer.",
            "source_urls": [HELIO_TC],
            "person": "Mira Chen",
            "previous_role": "vice president of engineering at Northstar Systems",
            "new_role": "chief technology officer",
        },
        "articles": [("TechCrunch", HELIO_TC, HELIO_TEXT)],
        "expected_status": "verified",
        "expected_review": False,
    },
    {
        "name": "unsupported previous role",
        "story": {
            "category": "talent_leadership",
            "headline": "Helio Robotics appoints Mira Chen as CTO",
            "summary": "Mira Chen joined Helio Robotics as CTO.",
            "source_urls": [HELIO_TC],
            "person": "Mira Chen",
            "previous_role": "chief executive officer at Zeta Corporation",
            "new_role": "chief technology officer",
        },
        "articles": [("TechCrunch", HELIO_TC, HELIO_TEXT)],
        "expected_status": "partially_verified",
        "expected_review": True,
    },
    {
        "name": "fully unsupported person",
        "story": {
            "category": "talent_leadership",
            "headline": "Unknown person joins an unknown company",
            "summary": "A person joined a company.",
            "source_urls": [HELIO_TC],
            "person": "Zephyr Quinn",
            "previous_role": "head of quantum at Nowhere Labs",
            "new_role": "chief strategy officer",
        },
        "articles": [("TechCrunch", HELIO_TC, HELIO_TEXT)],
        "expected_status": "unverified",
        "expected_review": True,
    },
    {
        "name": "invented source URL",
        "story": {
            "category": "fundraising",
            "headline": "NovaAI raises $12M Series A",
            "summary": "NovaAI raised $12M in Series A funding.",
            "source_urls": [NOVA_TC, "https://invented.example.com/novaai"],
            "company": "NovaAI",
            "round": "Series A",
            "amount": "$12M",
            "investors": ["Vertex Ventures"],
        },
        "articles": [("TechCrunch", NOVA_TC, NOVA_TEXT)],
        "expected_status": "verified",
        "expected_review": True,
    },
]

# ---------------------------------------------------------------------------
# Extraction conformance cases: recorded LLM responses, not model quality.
# ---------------------------------------------------------------------------
EXTRACTION_CASES: list[dict] = [
    {
        "name": "valid fundraising JSON",
        "article": {"title": "NovaAI raises $12M Series A", "url": NOVA_TC, "text": NOVA_TEXT},
        "response": {
            "relevance": "relevant",
            "story": {
                "category": "fundraising",
                "headline": "NovaAI raises $12M Series A",
                "company": "NovaAI",
                "round": "Series A",
                "amount": "$12M",
                "investors": ["Vertex Ventures"],
                "summary": "NovaAI raised $12M in Series A funding.",
                "source_urls": [NOVA_TC],
            },
        },
        "expected": {"outcome": "accepted", "category": "fundraising", "needs_review": True},
    },
    {
        "name": "valid leadership JSON",
        "article": {"title": "Helio appoints Mira Chen as CTO", "url": HELIO_TC, "text": HELIO_TEXT},
        "response": {
            "relevance": "relevant",
            "story": {
                "category": "talent_leadership",
                "headline": "Helio Robotics appoints Mira Chen as CTO",
                "person": "Mira Chen",
                "previous_role": "vice president of engineering at Northstar Systems",
                "new_role": "chief technology officer",
                "summary": "Mira Chen joined Helio Robotics as CTO.",
                "source_urls": [HELIO_TC],
            },
        },
        "expected": {"outcome": "accepted", "category": "talent_leadership", "needs_review": True},
    },
    {
        "name": "missing required company",
        "article": {"title": "Funding news", "url": NOVA_TC, "text": NOVA_TEXT},
        "response": {
            "relevance": "relevant",
            "story": {
                "category": "fundraising",
                "headline": "A startup raises money",
                "summary": "A startup raised money.",
                "source_urls": [NOVA_TC],
                "round": "Series A",
            },
        },
        "expected": {"outcome": "rejected", "category": None, "needs_review": None},
    },
    {
        "name": "irrelevant lifestyle story",
        "article": {"title": "Coffee gadgets", "url": COFFEE, "text": COFFEE_TEXT},
        "response": {
            "relevance": "irrelevant",
            "story": None,
            "reason": "lifestyle content, not startup news",
        },
        "expected": {"outcome": "irrelevant", "category": None, "needs_review": None},
    },
    {
        "name": "invented source URL is replaced and flagged",
        "article": {"title": "NovaAI raises $12M Series A", "url": NOVA_TC, "text": NOVA_TEXT},
        "response": {
            "relevance": "relevant",
            "story": {
                "category": "fundraising",
                "headline": "NovaAI raises $12M Series A",
                "company": "NovaAI",
                "round": "Series A",
                "amount": "$12M",
                "investors": ["Vertex Ventures"],
                "summary": "NovaAI raised $12M in Series A funding.",
                "source_urls": ["https://invented.example.com/novaai"],
            },
        },
        "expected": {
            "outcome": "accepted",
            "category": "fundraising",
            "needs_review": True,
            "source_url": NOVA_TC,
        },
    },
]
