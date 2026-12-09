---
license: cc-by-sa-4.0
language:
- en
pretty_name: CEOL Multiverse
size_categories:
- 10M<n<100M
tags:
- word-list
- english
configs:
- config_name: default
  data_files:
  - split: words
    path: words.parquet
---

# CEOL Multiverse

One big list of English words and word-like strings: {{count}} of them, in one plain file, sorted, free to download and reuse under CC BY-SA 4.0.

Version {{version}}, {{date_text}}. The site, with a lookup: {{site_url}}. The build: {{github_url}}.

## What it is

Version {{version}} is every string of the [CEOL Universe]({{universe_site}}), version {{source_version}}: words and their forms, hyphenated compounds, accented loanwords, contractions, and multiword terms, all lowercase. It will be updated more often than the CEOL Universe, and later versions may add strings from other sources.

## What it isn't

It isn't a dictionary, and it doesn't say which strings are words: there are no definitions, sources, or verdicts. About {{listed_rounded}} of the strings ({{listed}}) are in at least one of eight published dictionaries and word lists. Most of the rest turn up in scanned books (the Google Books Ngram corpus), so many are rare words, misspellings, or scanning errors.

It isn't the CEOL Universe, either, which records the evidence for each string. The CEOL Universe never reads this list.

## Files

| File | What it is | Size |
| --- | --- | --- |
| `words.txt` | UTF-8, one string per line, each line ending in a line feed, sorted by Unicode code point (the order of `LC_ALL=C sort`) | {{txt_size}} |
| `words.txt.gz` | `words.txt`, compressed with gzip | {{gz_size}} |
| `words.parquet` | The same strings in the same order, in columns {{columns}} (in characters) | {{parquet_size}} |
| `SHA256SUMS` | The SHA-256 hash of each of the three files | |
| `NOTICES.md` | The notices the strings' sources require | |
| `LICENSE` | The text of CC BY-SA 4.0 | |

## Use it

From a terminal:

```sh
curl -LO {{gz_url}}
gunzip words.txt.gz
wc -l words.txt   # {{count}}
```

From Python, with the `datasets` library:

```python
from datasets import load_dataset

words = load_dataset("ryanjosephkamp/ceol-multiverse", split="words", revision="v{{version}}")
print(words.num_rows)  # {{count}}
```

From DuckDB:

```sql
SELECT count(*) FROM 'hf://datasets/ryanjosephkamp/ceol-multiverse@v{{version}}/words.parquet';
```

To check a download, put `SHA256SUMS` beside it and run `shasum -a 256 -c SHA256SUMS --ignore-missing`.

## What's in version {{version}}

| Strings | Count |
| --- | ---: |
| Every string | {{count}} |
| Letters a to z only | {{plain}} |
| With a space | {{spaced}} |
| With an apostrophe | {{apostrophe}} |
| With a hyphen | {{hyphen}} |
| With an accent or a ligature | {{accented}} |

A string can have a space and a hyphen, so the rows overlap. Lengths run from {{shortest}} to {{longest}} characters.

## How it's built

The build reads the CEOL Universe's release file for version {{source_version}}, checked against its pinned SHA-256 hash and row count, and keeps only its strings. It sorts them by code point and writes the three files. It fails if a string repeats, isn't in Unicode normalization form C, or holds a control character or stray whitespace, and if any string the CEOL Universe holds back is on the list. Then it reads every file back and checks them against each other and against `SHA256SUMS`, and a second build must give the same bytes.

## License and credit

The list is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). You may use it for anything, including commercial work, as long as you credit it and release any changed version of the list under the same license. Its strings come from the CEOL Universe, version {{source_version}}, which is CC BY-SA 4.0, and `NOTICES.md` carries the notices the CEOL Universe's sources require.

Credit it as: *{{name}}, version {{version}} ({{date_text}}), by Ryan Kamp, CC BY-SA 4.0, https://huggingface.co/datasets/ryanjosephkamp/ceol-multiverse.*

## Versions

| Version | Date | Strings | What changed |
| --- | --- | ---: | --- |
| {{version}} | {{date_text}} | {{count}} | The first version: the strings of the CEOL Universe, version {{source_version}} |
