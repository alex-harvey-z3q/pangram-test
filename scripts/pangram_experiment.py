#!/usr/bin/env python3
"""Build and run a small Pangram false-positive experiment via the Pangram API."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import re
import sys
import textwrap
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = ROOT / "corpus_sources.json"
RAW_DIR = ROOT / "data" / "sources"
PROCESSED_DIR = ROOT / "data" / "processed"
RUNS_DIR = ROOT / "data" / "runs"
RESULTS_DIR = ROOT / "results"
SAMPLES_PATH = PROCESSED_DIR / "samples.jsonl"
LEDGER_PATH = RESULTS_DIR / "pangram_results.csv"
DEFAULT_PANGRAM_API_URL = "https://text.api.pangram.com/v3"
LEDGER_FIELDS = [
    "timestamp_utc",
    "sample_id",
    "result_source",
    "pangram_label",
    "ai_percent",
    "ai_assisted_percent",
    "human_percent",
    "headline",
    "prediction",
    "dashboard_link",
    "notes",
]


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    author: str
    year: int
    genre: str
    source: str
    url: str


def load_sources() -> list[Source]:
    with SOURCES_PATH.open("r", encoding="utf-8") as handle:
        return [Source(**item) for item in json.load(handle)]


def ensure_dirs() -> None:
    for path in [RAW_DIR, PROCESSED_DIR, RUNS_DIR, RESULTS_DIR]:
        path.mkdir(parents=True, exist_ok=True)


def download_sources(force: bool = False) -> None:
    ensure_dirs()
    for source in load_sources():
        target = RAW_DIR / f"{source.id}.txt"
        if target.exists() and not force:
            print(f"exists: {target}")
            continue
        print(f"download: {source.title}")
        request = urllib.request.Request(
            source.url,
            headers={"User-Agent": "pangram-false-positive-experiment/1.0"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            content = response.read().decode("utf-8", errors="replace")
        target.write_text(content, encoding="utf-8")


def strip_gutenberg_boilerplate(text: str) -> str:
    start_match = re.search(r"\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*", text, re.I | re.S)
    end_match = re.search(r"\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*", text, re.I | re.S)
    if start_match:
        text = text[start_match.end() :]
    if end_match:
        text = text[: end_match.start()]
    return text


def normalize_text(text: str) -> str:
    text = strip_gutenberg_boilerplate(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(?m)^\s*(chapter|book|section)\s+[ivxlcdm\d]+\.?\s*$", " ", text, flags=re.I)
    text = re.sub(r"\n{2,}", "\n\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def words_from_text(text: str) -> list[str]:
    return re.findall(r"\b[\w'’-]+\b|[.!?;:,]", text)


def clean_excerpt(tokens: list[str]) -> str:
    text = " ".join(tokens)
    text = re.sub(r"\s+([.!?;:,])", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    return textwrap.fill(text, width=88)


def build_samples(words_per_sample: int, samples_per_source: int, seed: int) -> None:
    ensure_dirs()
    rng = random.Random(seed)
    samples: list[dict[str, object]] = []

    for source in load_sources():
        raw_path = RAW_DIR / f"{source.id}.txt"
        if not raw_path.exists():
            raise FileNotFoundError(f"Missing {raw_path}; run `download` first.")
        tokens = words_from_text(normalize_text(raw_path.read_text(encoding="utf-8", errors="replace")))
        word_indexes = [index for index, token in enumerate(tokens) if re.match(r"\w", token)]
        if len(word_indexes) < words_per_sample:
            print(f"skip: {source.title} has too few words")
            continue

        max_start = max(0, len(word_indexes) - words_per_sample - 1)
        chosen_starts = sorted(rng.sample(range(max_start), k=min(samples_per_source, max_start)))

        for sample_number, word_start in enumerate(chosen_starts, start=1):
            token_start = word_indexes[word_start]
            token_end = word_indexes[word_start + words_per_sample - 1] + 1
            excerpt = clean_excerpt(tokens[token_start:token_end])
            digest = hashlib.sha256(f"{source.id}:{sample_number}:{excerpt}".encode("utf-8")).hexdigest()[:12]
            samples.append(
                {
                    "sample_id": f"{source.id}-{sample_number:02d}-{digest}",
                    "source_id": source.id,
                    "title": source.title,
                    "author": source.author,
                    "year": source.year,
                    "genre": source.genre,
                    "source": source.source,
                    "url": source.url,
                    "word_count": len(re.findall(r"\b[\w'’-]+\b", excerpt)),
                    "excerpt": excerpt,
                }
            )

    rng.shuffle(samples)
    with SAMPLES_PATH.open("w", encoding="utf-8") as handle:
        for sample in samples:
            handle.write(json.dumps(sample, ensure_ascii=False) + "\n")
    print(f"wrote {len(samples)} samples to {SAMPLES_PATH}")


def load_samples() -> list[dict[str, object]]:
    if not SAMPLES_PATH.exists():
        raise FileNotFoundError(f"Missing {SAMPLES_PATH}; run `build` first.")
    with SAMPLES_PATH.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def completed_sample_ids() -> set[str]:
    if not LEDGER_PATH.exists():
        return set()
    with LEDGER_PATH.open("r", encoding="utf-8", newline="") as handle:
        return {row["sample_id"] for row in csv.DictReader(handle)}


def ensure_ledger() -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    if LEDGER_PATH.exists():
        return
    with LEDGER_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=LEDGER_FIELDS)
        writer.writeheader()


def percent(value: object) -> str:
    if value is None or value == "":
        return ""
    try:
        return f"{float(value) * 100:.2f}"
    except (TypeError, ValueError):
        return str(value)


def call_pangram_api(text: str, api_key: str, api_url: str) -> dict[str, object]:
    payload = json.dumps({"text": text, "public_dashboard_link": True}).encode("utf-8")
    request = urllib.request.Request(
        api_url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key.strip(),
            "User-Agent": "pangram-false-positive-experiment/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace").strip()
        detail = f" Response body: {body}" if body else ""
        if "insufficient credits" in body.lower():
            raise RuntimeError(
                "Pangram accepted the request format but reported insufficient credits. "
                "Your API key may not have API credits available, even if the web UI has free daily checks."
                f"{detail}"
            ) from error
        if error.code == 401:
            raise RuntimeError(
                "Pangram rejected the API key with HTTP 401 Unauthorized. "
                "Check that PANGRAM_API_KEY is an API key from the Pangram dashboard "
                "and that your account has API access enabled."
                f"{detail}"
            ) from error
        if error.code == 404:
            raise RuntimeError(
                "Pangram returned HTTP 404 Not Found. Check PANGRAM_API_URL; "
                f"the default endpoint is {DEFAULT_PANGRAM_API_URL}."
                f"{detail}"
            ) from error
        raise RuntimeError(f"Pangram API request failed with HTTP {error.code}: {error.reason}.{detail}") from error


def run_api(limit: int | None, confirm_spend_credits: bool) -> None:
    if not confirm_spend_credits:
        raise RuntimeError("Refusing to spend Pangram credits without --confirm-spend-credits.")
    if limit is not None and limit < 1:
        raise ValueError("--limit must be greater than zero.")

    api_key = os.environ.get("PANGRAM_API_KEY")
    if not api_key:
        raise RuntimeError("Set PANGRAM_API_KEY before running API checks.")
    api_url = os.environ.get("PANGRAM_API_URL", DEFAULT_PANGRAM_API_URL)

    done = completed_sample_ids()
    pending = [sample for sample in load_samples() if sample["sample_id"] not in done]
    selected = pending if limit is None else pending[:limit]
    if not selected:
        raise RuntimeError("No pending samples remain.")

    ensure_ledger()
    with LEDGER_PATH.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=LEDGER_FIELDS)
        for sample in selected:
            print(f"checking: {sample['sample_id']}")
            result = call_pangram_api(str(sample["excerpt"]), api_key, api_url)
            writer.writerow(
                {
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "sample_id": sample["sample_id"],
                    "result_source": "api",
                    "pangram_label": result.get("prediction_short", ""),
                    "ai_percent": percent(result.get("fraction_ai")),
                    "ai_assisted_percent": percent(result.get("fraction_ai_assisted")),
                    "human_percent": percent(result.get("fraction_human")),
                    "headline": result.get("headline", ""),
                    "prediction": result.get("prediction", ""),
                    "dashboard_link": result.get("dashboard_link", ""),
                    "notes": "",
                }
            )
            handle.flush()
    print(f"recorded {len(selected)} API checks")


def summarize() -> None:
    samples_by_id = {sample["sample_id"]: sample for sample in load_samples()}
    if not LEDGER_PATH.exists():
        print("No Pangram results recorded yet.")
        return

    rows: list[dict[str, str]] = []
    with LEDGER_PATH.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    total = len(rows)
    false_positive_rows = [
        row
        for row in rows
        if row["pangram_label"].strip().lower() not in {"human", "likely human", "human-written"}
    ]
    print(f"Recorded checks: {total}")
    print(f"Potential false positives: {len(false_positive_rows)}")
    if total:
        print(f"Potential false-positive rate: {len(false_positive_rows) / total:.1%}")

    by_genre: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        sample = samples_by_id.get(row["sample_id"], {})
        by_genre.setdefault(str(sample.get("genre", "unknown")), []).append(row)

    for genre, genre_rows in sorted(by_genre.items()):
        fp = [
            row
            for row in genre_rows
            if row["pangram_label"].strip().lower() not in {"human", "likely human", "human-written"}
        ]
        print(f"{genre}: {len(fp)}/{len(genre_rows)} potential false positives")


def main() -> None:
    parser = argparse.ArgumentParser(description="Pangram classical-text false-positive experiment")
    subparsers = parser.add_subparsers(dest="command", required=True)

    download_parser = subparsers.add_parser("download", help="download public-domain source texts")
    download_parser.add_argument("--force", action="store_true", help="re-download existing files")

    build_parser = subparsers.add_parser("build", help="build reproducible local samples")
    build_parser.add_argument("--words", type=int, default=700, help="words per excerpt")
    build_parser.add_argument("--per-source", type=int, default=4, help="samples per source")
    build_parser.add_argument("--seed", type=int, default=20260529, help="random seed")

    api_parser = subparsers.add_parser("run-api", help="run pending samples through the Pangram API")
    api_parser.add_argument("--limit", type=int, help="maximum checks to run; omit to run all pending samples")
    api_parser.add_argument(
        "--confirm-spend-credits",
        action="store_true",
        help="required because this consumes Pangram credits",
    )

    subparsers.add_parser("summary", help="summarize recorded Pangram results")

    args = parser.parse_args()
    if args.command == "download":
        download_sources(force=args.force)
    elif args.command == "build":
        build_samples(words_per_sample=args.words, samples_per_source=args.per_source, seed=args.seed)
    elif args.command == "run-api":
        run_api(limit=args.limit, confirm_spend_credits=args.confirm_spend_credits)
    elif args.command == "summary":
        summarize()


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(1)
