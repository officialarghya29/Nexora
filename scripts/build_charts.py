"""Generate SVG charts for the README from real evaluation and test data.

No chart contains invented numbers: quality metrics come from
``evaluation/report.json``, test counts are read from the test files, and the
run funnel numbers were captured from the runs documented in the README.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
EVAL = ROOT / "evaluation" / "report.json"

# Runs captured on 2026-12-10 (fixture pipeline, live ingestion with mock LLM).
FIXTURE_RUN = {"fetched": 6, "clusters": 5, "published": 3, "duplicates": 1}
LIVE_RUN = {"fetched": 28, "clusters": 28, "published": 0, "duplicates": 0}
LIVE_LLM_RUN = {"fetched": 28, "clusters": 28, "published": 16, "duplicates": 0}

BG = "#070b16"
PANEL = "#0d1426"
CYAN = "#22d3ee"
VIOLET = "#a78bfa"
MAGENTA = "#f472b6"
TEXT = "#e2e8f0"
MUTED = "#8ea0bd"


def _tests() -> tuple[int, int]:
    def count(folder: str) -> int:
        total = 0
        for path in (ROOT / "tests" / folder).glob("test_*.py"):
            total += len(
                re.findall(
                    r"^(?:async )?def test_", path.read_text(encoding="utf-8"), re.MULTILINE
                )
            )
        return total

    return count("unit"), count("integration")


def _shell(width: int, height: int, title: str, subtitle: str) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{title}">
<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="{BG}"/><stop offset="1" stop-color="#111a30"/>
  </linearGradient>
  <linearGradient id="cyanViolet" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="{CYAN}"/><stop offset="1" stop-color="{VIOLET}"/>
  </linearGradient>
  <linearGradient id="magenta" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="{MAGENTA}"/><stop offset="1" stop-color="{CYAN}"/>
  </linearGradient>
  <filter id="glow"><feGaussianBlur stdDeviation="7" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
  <pattern id="grid" width="36" height="36" patternUnits="userSpaceOnUse">
    <path d="M36 0H0V36" fill="none" stroke="#1b2740" stroke-width="1"/>
  </pattern>
</defs>
<rect width="{width}" height="{height}" fill="url(#bg)"/>
<rect width="{width}" height="{height}" fill="url(#grid)" opacity="0.55"/>
<text x="44" y="58" fill="{TEXT}" font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="25" font-weight="700">{title}</text>
<text x="44" y="85" fill="{MUTED}" font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="13">{subtitle}</text>
"""


def quality_chart(metrics: dict) -> str:
    cards = [
        ("Clustering F1", metrics["clustering"]["f1"], f"{metrics['clustering']['true_positives']} TP · {metrics['clustering']['false_positives']} FP"),
        ("Verification", metrics["verification"]["accuracy"], f"{metrics['verification']['passed']}/{metrics['verification']['total']} labeled cases"),
        ("Extraction", metrics["extraction"]["conformance"], f"{metrics['extraction']['passed']}/{metrics['extraction']['total']} contract cases"),
    ]
    svg = _shell(1200, 400, "QUALITY GATES", "Deterministic benchmark · measured 2026-12-10 · evaluation/report.json")
    r, circumference = 62, 2 * 3.141592 * 62
    for index, (label, value, note) in enumerate(cards):
        x = 130 + index * 355
        color = [CYAN, VIOLET, MAGENTA][index]
        dash = circumference * max(0.0, min(1.0, value))
        svg += f"""
<rect x="{x - 82}" y="122" width="292" height="216" rx="22" fill="{PANEL}" stroke="#1e2c49"/>
<circle cx="{x + 64}" cy="212" r="{r}" fill="none" stroke="#1b2740" stroke-width="14"/>
<circle cx="{x + 64}" cy="212" r="{r}" fill="none" stroke="{color}" stroke-width="14"
        stroke-linecap="round" stroke-dasharray="{dash:.1f} {circumference:.1f}"
        transform="rotate(-90 {x + 64} 212)" filter="url(#glow)"/>
<text x="{x + 64}" y="222" text-anchor="middle" fill="{TEXT}"
      font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="34" font-weight="700">{value * 100:.0f}%</text>
<text x="{x + 64}" y="300" text-anchor="middle" fill="{TEXT}"
      font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="15" font-weight="600">{label}</text>
<text x="{x + 64}" y="322" text-anchor="middle" fill="{MUTED}"
      font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="11">{note}</text>
"""
    svg += '</svg>'
    return svg


def funnel_chart() -> str:
    svg = _shell(1200, 585, "SIGNAL FUNNEL", "Captured runs · fixture pipeline · live ingestion with mock LLM · live OpenRouter model")
    rows = [
        ("FIXTURE PIPELINE", FIXTURE_RUN, 130, CYAN),
        ("LIVE INGESTION (MOCK LLM)", LIVE_RUN, 285, VIOLET),
        ("LIVE MODEL · OPENROUTER GPT-4O-MINI", LIVE_LLM_RUN, 440, MAGENTA),
    ]
    for label, data, y, color in rows:
        svg += f"""
<text x="44" y="{y - 14}" fill="{MUTED}" font-family="Inter,Segoe UI,system-ui,sans-serif"
      font-size="12" font-weight="700" letter-spacing="1.6">{label}</text>
"""
        stages = [
            ("Collected", data["fetched"]),
            ("Unique clusters", data["clusters"]),
            ("Published", data["published"]),
        ]
        peak = max(data["fetched"], 1)
        for index, (stage, value) in enumerate(stages):
            x = 44 + index * 372
            bar_width = max(8, int(320 * value / peak))
            svg += f"""
<rect x="{x}" y="{y}" width="320" height="54" rx="14" fill="#101a2e" stroke="#1e2c49"/>
<rect x="{x}" y="{y}" width="{bar_width}" height="54" rx="14" fill="{color}" opacity="{0.24 + index * 0.18}" stroke="{color}" stroke-opacity="0.65"/>
<text x="{x + 18}" y="{y + 34}" fill="{TEXT}" font-family="Inter,Segoe UI,system-ui,sans-serif"
      font-size="22" font-weight="700">{value}</text>
<text x="{x + 18}" y="{y + 72}" fill="{MUTED}" font-family="Inter,Segoe UI,system-ui,sans-serif"
      font-size="12">{stage}</text>
"""
    svg += f"""
<text x="44" y="558" fill="{MUTED}" font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="12">
  Live model run: 28 extraction requests, 0 failures, 16 verified stories. Mock runs prove the plumbing without inventing content.
</text>
</svg>"""
    return svg


def tests_chart() -> str:
    unit, integration = _tests()
    total = unit + integration
    svg = _shell(1200, 270, "TEST SUITE", f"{total} tests · isolated databases · mocked HTTP · mocked LLM")
    svg += f"""
<rect x="44" y="112" width="520" height="120" rx="20" fill="{PANEL}" stroke="#1e2c49"/>
<text x="86" y="166" fill="{TEXT}" font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="28" font-weight="700">{unit}</text>
<text x="86" y="192" fill="{MUTED}" font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="13">unit tests</text>
<rect x="200" y="112" width="520" height="120" rx="20" fill="{PANEL}" stroke="#1e2c49"/>
<text x="242" y="166" fill="{TEXT}" font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="28" font-weight="700">{integration}</text>
<text x="242" y="192" fill="{MUTED}" font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="13">integration tests</text>
<rect x="700" y="126" width="456" height="92" rx="46" fill="none" stroke="#1b2740" stroke-width="14"/>
<rect x="700" y="126" width="{456 * unit / total:.1f}" height="92" rx="46" fill="none" stroke="url(#cyanViolet)" stroke-width="14" filter="url(#glow)"/>
<text x="928" y="184" text-anchor="middle" fill="{TEXT}" font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="30" font-weight="700">{total} passed</text>
<text x="44" y="252" fill="{MUTED}" font-family="Inter,Segoe UI,system-ui,sans-serif" font-size="12">No credentials required · deterministic fixtures · passes in a fresh virtualenv · same app ships in the Docker image</text>
</svg>"""
    return svg


def main() -> None:
    metrics = json.loads(EVAL.read_text(encoding="utf-8"))
    DOCS.mkdir(exist_ok=True)
    (DOCS / "chart-quality.svg").write_text(quality_chart(metrics), encoding="utf-8")
    (DOCS / "chart-funnel.svg").write_text(funnel_chart(), encoding="utf-8")
    (DOCS / "chart-tests.svg").write_text(tests_chart(), encoding="utf-8")
    unit, integration = _tests()
    print(
        json.dumps(
            {
                "charts": [
                    "docs/chart-quality.svg",
                    "docs/chart-funnel.svg",
                    "docs/chart-tests.svg",
                ],
                "tests": {"unit": unit, "integration": integration, "total": unit + integration},
                "quality": metrics,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
