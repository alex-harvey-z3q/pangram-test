# Pangram False-Positive Experiment

This workspace builds a local corpus of public-domain classical texts and runs
the generated samples through the Pangram API.

## Setup

Set your Pangram API key before running checks:

```sh
export PANGRAM_API_KEY="your_api_key_here"
```

The default endpoint is `https://text.api.pangram.com/v3`. If Pangram support
directs your account to a different endpoint, override it:

```sh
export PANGRAM_API_URL="https://text.api.pangramlabs.com/v3"
```

## Workflow

1. Download source texts:

   ```sh
   python3 scripts/pangram_experiment.py download
   ```

2. Build reproducible excerpts:

   ```sh
   python3 scripts/pangram_experiment.py build --words 700 --per-source 4
   ```

3. Run the next Pangram API batch:

   ```sh
   python3 scripts/pangram_experiment.py run-api --confirm-spend-credits
   ```

   The confirmation flag is required because each API call may consume one
   Pangram credit. The script refuses to call Pangram without it.

4. For a small test run, pass a limit:

   ```sh
   python3 scripts/pangram_experiment.py run-api --limit 4 --confirm-spend-credits
   ```

5. Summarize recorded results:

   ```sh
   python3 scripts/pangram_experiment.py summary
   ```

6. Generate a Markdown report:

   ```sh
   python3 scripts/results_to_markdown.py
   ```

## Corpus

Sources are listed in `corpus_sources.json` and currently come from Project
Gutenberg. The default build creates 40 excerpts total: 10 sources times 4
samples per source.

The runner stores raw downloaded texts in `data/sources/`, generated excerpts in
`data/processed/samples.jsonl`, and Pangram result logs in
`results/pangram_results.csv`.

## Troubleshooting

`HTTP 401 Unauthorized` means Pangram rejected the API key before any result was
recorded. Check that `PANGRAM_API_KEY` is an API key from the Pangram dashboard
and that your account has API access enabled.

`Insufficient credits` means the API key is reaching Pangram, but the account
does not currently have API credits available. The free web UI checks may not be
the same credit pool as API credits.

`HTTP 404 Not Found` usually means `PANGRAM_API_URL` points at the wrong host or
path. Unset it to return to the default endpoint:

```sh
unset PANGRAM_API_URL
```
