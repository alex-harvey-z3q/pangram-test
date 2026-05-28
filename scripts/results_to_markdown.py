#!/usr/bin/env python3
"""Convert Pangram experiment CSV results to a Markdown report."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RESULTS = ROOT / "results" / "pangram_results.csv"
DEFAULT_SAMPLES = ROOT / "data" / "processed" / "samples.jsonl"
DEFAULT_OUTPUT = ROOT / "results" / "pangram_report.md"
HUMAN_LABELS = {"human", "likely human", "human-written"}


def load_samples(path: Path) -> dict[str, dict[str, object]]:
    if not path.exists():
        return {}
    samples: dict[str, dict[str, object]] = {}
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            sample = json.loads(line)
            samples[str(sample["sample_id"])] = sample
    return samples


def load_results(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Missing results CSV: {path}")
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def escape_cell(value: object) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\n", " ").replace("\r", " ")
    text = text.replace("|", "\\|")
    return text.strip()


def is_potential_false_positive(row: dict[str, str]) -> bool:
    return row.get("pangram_label", "").strip().lower() not in HUMAN_LABELS


def pct(numerator: int, denominator: int) -> str:
    if denominator == 0:
        return "0.0%"
    return f"{numerator / denominator:.1%}"


def build_report(rows: list[dict[str, str]], samples: dict[str, dict[str, object]]) -> str:
    total = len(rows)
    false_positive_count = sum(1 for row in rows if is_potential_false_positive(row))

    lines = [
        "# Pangram Experiment Results",
        "",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        "",
        "## Summary",
        "",
        f"- Recorded checks: {total}",
        f"- Potential false positives: {false_positive_count}",
        f"- Potential false-positive rate: {pct(false_positive_count, total)}",
        "",
    ]

    by_genre: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        sample = samples.get(row.get("sample_id", ""), {})
        genre = str(sample.get("genre", "unknown"))
        by_genre.setdefault(genre, []).append(row)

    if by_genre:
        lines.extend(
            [
                "## By Genre",
                "",
                "| Genre | Checks | Potential false positives | Rate |",
                "|---|---:|---:|---:|",
            ]
        )
        for genre, genre_rows in sorted(by_genre.items()):
            fp_count = sum(1 for row in genre_rows if is_potential_false_positive(row))
            lines.append(f"| {escape_cell(genre)} | {len(genre_rows)} | {fp_count} | {pct(fp_count, len(genre_rows))} |")
        lines.append("")

    label_counts = Counter(row.get("pangram_label", "") or "unknown" for row in rows)
    if label_counts:
        lines.extend(
            [
                "## By Pangram Label",
                "",
                "| Label | Count |",
                "|---|---:|",
            ]
        )
        for label, count in sorted(label_counts.items()):
            lines.append(f"| {escape_cell(label)} | {count} |")
        lines.append("")

    lines.extend(
        [
            "## Results",
            "",
            "| Sample ID | Title | Author | Genre | Year | Label | AI % | AI-assisted % | Human % | Dashboard |",
            "|---|---|---|---|---:|---|---:|---:|---:|---|",
        ]
    )

    for row in rows:
        sample = samples.get(row.get("sample_id", ""), {})
        dashboard_link = row.get("dashboard_link", "")
        dashboard = f"[link]({dashboard_link})" if dashboard_link else ""
        lines.append(
            "| "
            + " | ".join(
                [
                    escape_cell(row.get("sample_id", "")),
                    escape_cell(sample.get("title", "")),
                    escape_cell(sample.get("author", "")),
                    escape_cell(sample.get("genre", "")),
                    escape_cell(sample.get("year", "")),
                    escape_cell(row.get("pangram_label", "")),
                    escape_cell(row.get("ai_percent", "")),
                    escape_cell(row.get("ai_assisted_percent", "")),
                    escape_cell(row.get("human_percent", "")),
                    dashboard,
                ]
            )
            + " |"
        )

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert Pangram results CSV to Markdown")
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS, help="input Pangram results CSV")
    parser.add_argument("--samples", type=Path, default=DEFAULT_SAMPLES, help="input samples JSONL metadata")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="output Markdown report")
    args = parser.parse_args()

    rows = load_results(args.results)
    samples = load_samples(args.samples)
    report = build_report(rows, samples)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
