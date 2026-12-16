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

> {{statement}}

## What it is

Version {{version}} holds every candidate string of the [CEOL Universe]({{universe_site}}), version {{source_version}}: all {{universe_count}}, including the ones its own release leaves out. {{near_members}}

The strings include words and their forms, hyphenated compounds, accented loanwords, contractions, and multiword terms, all lowercase. It will be updated more often than the CEOL Universe, and later versions may add strings from other sources.

## What it isn't

It isn't a dictionary, and it doesn't say which strings are words or where any of them came from: there are no definitions, sources, or verdicts. About {{listed_rounded}} of the strings are in at least one of the eight published word lists the CEOL Universe counts. The rest are on none of them, and many are rare words, misspellings, names, or scanning errors.

It isn't the CEOL Universe, either, which records the evidence for each string. The CEOL Universe never reads this list.

## Files

| File | What it is | Size |
| --- | --- | --- |
| `words.txt` | UTF-8, one string per line, each line ending in a line feed, sorted by Unicode code point (the order of `LC_ALL=C sort`) | {{txt_size}} |
| `words.txt.gz` | `words.txt`, compressed with gzip | {{gz_size}} |
| `words.parquet` | The same strings in the same order, in three columns: `word`; `length`, in characters; and `lead`, which is "{{lead_value}}" on every row, because the list doesn't say where any string came from | {{parquet_size}} |
| `SHA256SUMS` | The SHA-256 hash of each of the three files | |
| `NOTICES.md` | The notices the strings' sources require | |
| `LICENSE` | The text of CC BY-SA 4.0 | |

## Use it

From a terminal:

```sh
curl -fL -o words.txt.gz '{{gz_url}}'
gunzip words.txt.gz
wc -l words.txt
```

`wc -l` prints {{count}}.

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
| From the CEOL Universe | {{universe_count}} |
| Near-members and others | {{more_count}} |
| Letters a to z only | {{plain}} |
| With a space | {{spaced}} |
| With an apostrophe | {{apostrophe}} |
| With a hyphen | {{hyphen}} |
| With an accent or a ligature | {{accented}} |

A string can have a space and a hyphen, so the rows below the first three overlap. Lengths run from {{shortest}} to {{longest}} characters.

## How it's built

The build reads the CEOL Universe's release for version {{source_version}}, the candidates its release leaves out, other strings, and the near-members. Each file of strings must match its pinned SHA-256 hash and row count. The build checks the CEOL Universe's notices by hash only. The CEOL Universe's inputs together must match its {{universe_count}} candidates exactly. The build keeps only the strings, merges them into one set, sorts it by code point, and writes the three files. Which input a string came from changes no byte: no file, column, metadata key, row group, or order follows the inputs. The build fails if a string isn't in Unicode normalization form C, or holds a control character or stray whitespace. Then it reads every file back and checks that it holds exactly the inputs' strings, that the files agree with each other and with `SHA256SUMS`, and a second build must give the same bytes.

## License and credit

The list is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). You may copy, change, and share it for any purpose, including commercial work. When you share it, or a changed version of it, credit it, link to the license, and say whether you changed it. Share a changed version under CC BY-SA 4.0 or a license compatible with it. Its strings include those of the CEOL Universe, version {{source_version}}, which is CC BY-SA 4.0, and its near-members come from the Google Books Ngram corpus, which is CC BY 3.0. `NOTICES.md` carries the notices.

Credit it as: *{{name}}, version {{version}} ({{date_text}}), by Ryan Kamp, CC BY-SA 4.0, https://huggingface.co/datasets/ryanjosephkamp/ceol-multiverse.*

## Versions

| Version | Date | Strings | What changed |
| --- | --- | ---: | --- |
| {{version}} | {{date_text}} | {{count}} | The first version: every candidate string of the CEOL Universe, version {{source_version}}, other strings, and the near-members |
