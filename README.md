# CEOL Multiverse

One big list of English words and word-like strings: 10,264,273 of them in version 1 (December 9, 2026), one per line, sorted, free to download and reuse under CC BY-SA 4.0.

- **The list:** [huggingface.co/datasets/ryanjosephkamp/ceol-multiverse](https://huggingface.co/datasets/ryanjosephkamp/ceol-multiverse)
- **The site, with a lookup:** [ceol-multiverse.pages.dev](https://ceol-multiverse.pages.dev/)

This repository holds the build: the code that makes the list's files, its site, and its dataset card, and the tests that check them. The data itself lives on Hugging Face, not here.

## What it is

Version 1 is every string of the [CEOL Universe](https://common-english-openlist.pages.dev/), version 2.1, in one sorted file: words and their forms, hyphenated compounds, accented loanwords, contractions, and multiword terms, all lowercase. It will be updated more often than the CEOL Universe, and later versions may add strings from other sources.

## What it isn't

It isn't a dictionary, and it doesn't say which strings are words: there are no definitions, sources, or verdicts. About 1.4 million of the strings (1,384,833) are in at least one of eight published dictionaries and word lists. Most of the rest turn up in scanned books (the Google Books Ngram corpus), so many are rare words, misspellings, or scanning errors.

It isn't the CEOL Universe, either, which records the evidence for each string. The CEOL Universe never reads this list.

## The files

| File | What it is |
| --- | --- |
| `words.txt` | UTF-8, one string per line, each line ending in a line feed, sorted by Unicode code point (the order of `LC_ALL=C sort`); 103.7 MB |
| `words.txt.gz` | `words.txt`, compressed with gzip; 28.9 MB |
| `words.parquet` | The same strings in the same order, in two columns: `word` and `length` (in characters); 41.7 MB |
| `SHA256SUMS` | The SHA-256 hash of each of the three files |
| `NOTICES.md` | The notices the strings' sources require (also in this repository) |

## Build it

It needs Python 3.11 or later and `pip install -r requirements.txt`. The pyarrow version is pinned, because the Parquet file's bytes depend on it.

```sh
make test      # the unit tests, on small lists; needs nothing else
make build     # the files, the site, and the dataset folder, then every check on them
make check     # build, test, scan, and a second build that must give the same bytes
make preview   # serve the built site at http://localhost:8765
```

`make build` reads the CEOL Universe's release files for version 2.1, which aren't public yet, so only a copy that has them can run it. `inputs.example.toml` shows what `inputs.toml` names: the release file and its notices, each with its pinned SHA-256 hash, and the files of strings that must never be on the list.

Every `make build` checks that:

- the release file matches its pinned hash and row count;
- no string repeats, and every string is in Unicode normalization form C, with no control character, no stray whitespace, and no character outside the Basic Multilingual Plane;
- no string that the CEOL Universe or the English OpenList holds back is on the list: the build reads each exclusion file and fails if any of its strings is in `words.txt`, `words.txt.gz`, or `words.parquet`;
- the Parquet file has only the `word` and `length` columns, and only the release's own metadata;
- the three files hold the same strings in the same order, the site's lookup pieces join to make `words.txt`, the dataset folder's files are the build's, and `SHA256SUMS` matches.

`make scan` checks the repository's text, the site, the dataset card, and the commit messages against a local list of terms that must never be published.

## What's where

| Path | What it is |
| --- | --- |
| `multiverse.toml` | The release: its version, date, and links |
| `multiverse/data.py` | The list's files, `NOTICES.md`, and `manifest.json` |
| `multiverse/site.py` | The one-page site and its lookup pieces |
| `multiverse/hf.py` | The Hugging Face dataset folder |
| `multiverse/check.py` | The checks on a finished build |
| `multiverse/scan.py` | The text scan |
| `site/` | The page's template, styles, and script |
| `hf/README.md` | The dataset card's template |
| `tests/` | The unit tests |

## A new version

1. Set `version`, `date`, and `hf_revision` in `multiverse.toml`, and add a row to the card's table of versions.
2. Run `make check`.
3. Upload `dist/hf` to the Hugging Face dataset and tag the commit `v<version>`.
4. Deploy `dist/site` to Cloudflare Pages.

## License

The list is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) (`LICENSE-DATA`), because its strings come from the CEOL Universe, which is CC BY-SA 4.0. `NOTICES.md` carries the notices its sources require. The code in this repository is under the MIT License (`LICENSE`).
