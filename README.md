# CEOL Multiverse

One big list of English words and word-like strings: 17,160,974 of them in version 1 (December 9, 2026), one per line, sorted, free to download and reuse under CC BY-SA 4.0.

> Some words here appear in no published source of the CEOL Universe. They may come from word lists the CEOL can't publish, from sources it doesn't use, or from my own work, and the list doesn't say which.

- **The list:** [huggingface.co/datasets/ryanjosephkamp/ceol-multiverse](https://huggingface.co/datasets/ryanjosephkamp/ceol-multiverse)
- **The site, with a lookup:** [ceol-multiverse.pages.dev](https://ceol-multiverse.pages.dev/)

This repository holds the build: the code that makes the list's files, its site, and its dataset card, and the tests that check them. The data itself lives on Hugging Face, not here.

## What it is

Version 1 holds every candidate string of the [CEOL Universe](https://common-english-openlist.pages.dev/), version 2.1: all 10,296,274, including the ones its own release leaves out. It adds 6,864,700 more, nearly all of them near-members: strings that turn up in Google Books 2020 and fit the CEOL Universe's grammar for an English word, but that it doesn't hold. A random sample of them is mostly scanning errors, run-together words, misspellings, names, and words from other languages.

The strings include words and their forms, hyphenated compounds, accented loanwords, contractions, and multiword terms, all lowercase, in one sorted file. It will be updated more often than the CEOL Universe, and later versions may add strings from other sources.

## What it isn't

It isn't a dictionary, and it doesn't say which strings are words or where any of them came from: there are no definitions, sources, or verdicts. About 1.4 million of the strings are in at least one of the eight published word lists the CEOL Universe counts. The rest are on none of them, and many are rare words, misspellings, names, or scanning errors.

It isn't the CEOL Universe, either, which records the evidence for each string. The CEOL Universe never reads this list.

## The files

| File | What it is |
| --- | --- |
| `words.txt` | UTF-8, one string per line, each line ending in a line feed, sorted by Unicode code point (the order of `LC_ALL=C sort`); 173.1 MB |
| `words.txt.gz` | `words.txt`, compressed with gzip; 48.0 MB |
| `words.parquet` | The same strings in the same order, in three columns: `word`; `length`, in characters; and `lead`, which is "not disclosed" on every row, because the list doesn't say where any string came from; 69.0 MB |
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

`make build` reads the CEOL Universe's files for version 2.1, which aren't public yet, so only a copy that has them can run it. `inputs.example.toml` shows what `inputs.toml` names, including the CEOL Universe's release and its notices, the other files of strings the list holds, the file of the CEOL Universe's candidates, and the near-members, one separable input.

Every `make build` checks that:

- each file of strings matches its pinned SHA-256 hash and row count and repeats no string;
- the CEOL Universe's notices match their pinned hash;
- the CEOL Universe's inputs add up to exactly its 10,296,274 candidates;
- `words.txt` is exactly the inputs' strings, merged: none missing and none added;
- every string is in Unicode normalization form C, with no control character, no stray whitespace, and no character outside the Basic Multilingual Plane;
- nothing tells which input a string came from: the build merges the inputs into one set before it writes anything, the files are sorted by code point, the Parquet file has only the `word`, `length`, and `lead` columns, `lead` has one value on every row, its row groups are a fixed size, its metadata keys are the release's own, and the data folder, the site, and the dataset folder hold only their own files;
- the three files hold the same strings in the same order, the site's lookup pieces join to make `words.txt`, the dataset folder's files are the build's, and `SHA256SUMS` matches.

`make scan` checks the repository's text, the site, the dataset card, and the commit messages against a local list of terms that must never be published.

## What's where

| Path | What it is |
| --- | --- |
| `multiverse.toml` | The release: its version, date, links, statement, and lead marker |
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
2. Run `make check`. If the notices differ, review `dist/data/NOTICES.md`. Run `make notices` to accept the changes, then rerun `make check`.
3. Upload `dist/hf` to the Hugging Face dataset and tag the commit `v<version>`.
4. Deploy `dist/site` to Cloudflare Pages.

## License

The list is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) (`LICENSE-DATA`), because it holds the strings of the CEOL Universe, which is CC BY-SA 4.0. `NOTICES.md` carries the notices, the Google Books Ngram corpus's (CC BY 3.0) among them. The code in this repository is under the MIT License (`LICENSE`).
