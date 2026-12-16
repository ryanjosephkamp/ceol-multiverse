"""The list's files: words.txt, words.txt.gz, words.parquet, SHA256SUMS, NOTICES.md, and manifest.json.

Every file is a function of the set of strings and multiverse.toml alone: the inputs are merged
into one set and sorted, so which input a string came from changes no byte, and two builds from
the same inputs give the same bytes.
"""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from multiverse.common import (DATA_FILES, ROOT, BuildError, Release, check_pin, is_sorted_unique,
                               read_input, sha256_file, shape_counts, string_problems)

NOTICES_HEADER = """\
# Notices: the {name}

The {name} is licensed under the Creative Commons Attribution-ShareAlike 4.0 International License (CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/). Its full text is in `LICENSE-DATA` in the repository and `LICENSE` in the dataset.

Version {version} holds every candidate string of {source}, version {source_version}, by Ryan Kamp, which is licensed under CC BY-SA 4.0 ({universe_site}){more}. The {name} keeps the strings and none of their fields, and sorts them by Unicode code point.

{statement}

{google_books}{source_cap}'s notices follow, verbatim. They name fields that {source} carries and the {name} doesn't.

---

"""

NEAR_MEMBERS = (", and other strings, nearly all of them near-members: English 1-gram types of the Google Books "
                "Ngram corpus that the CEOL Universe's grammar for an English word admits")

GOOGLE_BOOKS = """\
## The Google Books Ngram corpus

The near-members are English 1-gram types of the Google Books Ngram corpus, version 20200217 (googlebooks-eng-20200217; https://storage.googleapis.com/books/ngrams/books/datasetsv3.html), that the CEOL Universe's grammar for an English word admits and that the CEOL Universe doesn't hold. The export page states: "This compilation is licensed under a Creative Commons Attribution 3.0 Unported License" (http://creativecommons.org/licenses/by/3.0/). The {name} keeps only the strings, none of the counts. The corpus is described by Jean-Baptiste Michel and colleagues, "Quantitative Analysis of Culture Using Millions of Digitized Books", Science 331 (2011).

"""


@dataclass
class Contents:
    """The merged strings, and counts of them that say nothing about any one string."""
    words: list[str]
    notices: str
    in_universe: int
    near_members_added: int
    has_near_members: bool
    parts: dict[str, int]
    labeled: set[str] | None = None


def gather(inputs: dict, per_row: bool = False) -> Contents:
    """Read every input and merge them into one set of strings.

    `[universe]` is the CEOL Universe's release. Each `[[include]]` adds strings; those marked
    `part_of_universe` must, with the release, make up exactly the strings of
    `[universe_candidates]`. `[near_members]` is one separable input: leave it out and the list is
    the rest. With `per_row`, `labeled` holds the strings that no input marked `published` holds
    (the release and the near-members count as published).
    """
    if not inputs.get("universe_candidates"):
        raise BuildError("missing [universe_candidates] for the CEOL Universe's candidates")
    u = inputs.get("universe", {})
    release_words = read_input(u, "the CEOL Universe release")
    if not u.get("notices"):
        raise BuildError("the CEOL Universe notices: missing path")
    notices = Path(u["notices"])
    check_pin(notices, u.get("notices_sha256"), "the CEOL Universe notices")
    universe = set(release_words)
    parts = {"the CEOL Universe release": len(release_words)}
    part_sum = len(release_words)
    del release_words
    extra: set[str] = set()
    published = set(universe) if per_row else set()
    for item in inputs.get("include", []):
        strings = read_input(item, item["name"])
        parts[item["name"]] = len(strings)
        if item.get("part_of_universe"):
            overlap = len(universe.intersection(strings))
            if overlap:
                raise BuildError(f"{item['name']}: {overlap} strings already in the CEOL Universe's other inputs")
            universe.update(strings)
            part_sum += len(strings)
        else:
            extra.update(strings)
        if per_row and item.get("published"):
            published.update(strings)

    full = read_input(inputs["universe_candidates"], "the CEOL Universe's candidates")
    if part_sum != len(full) or len(universe) != len(full) or not universe.issuperset(full):
        raise BuildError(f"the CEOL Universe's inputs sum to {part_sum:,} strings ({len(universe):,} "
                         f"distinct); its candidates are {len(full):,}")
    del full
    in_universe = len(universe)
    words = universe
    words.update(extra)
    del extra

    near_added, has_near = 0, False
    nm = inputs.get("near_members")
    if nm is not None:
        strings = read_input(nm, "the near-members")
        before = len(words)
        words.update(strings)
        near_added, has_near = len(words) - before, True
        parts["the near-members"] = len(strings)
        if per_row and nm.get("published", True):
            published.update(strings)
        del strings

    labeled = (words - published) if per_row else None
    return Contents(words=list(words), notices=notices.read_text(encoding="utf-8"), in_universe=in_universe,
                    near_members_added=near_added, has_near_members=has_near, parts=parts, labeled=labeled)


def sort_words(words: list[str]) -> list[str]:
    """Sorted by Unicode code point, which is also the byte order of UTF-8 and of `LC_ALL=C sort`."""
    return sorted(words)


def validate(words: list[str]) -> None:
    """Fail on a duplicate or a malformed string."""
    if len(set(words)) != len(words):
        raise BuildError(f"{len(words) - len(set(words))} duplicate strings")
    problems = string_problems(words)
    if problems:
        raise BuildError(f"malformed strings: {problems}")


def text_bytes(words: list[str]) -> bytes:
    """One string per line, UTF-8, each line ending in a line feed."""
    return ("\n".join(words) + "\n").encode("utf-8") if words else b""


def gzip_bytes(data: bytes) -> bytes:
    """gzip with no file name and a zero timestamp, so the bytes depend only on the data."""
    return gzip.compress(data, compresslevel=9, mtime=0)


def lead_array(words: list[str], release: Release, labeled: set[str] | None) -> pa.Array:
    if release.marker == "uniform":
        return pa.array([release.marker_value] * len(words), type=pa.string())
    if labeled is None:
        raise BuildError("the per-row marker needs the set of strings to label")
    return pa.array([release.per_row_value if w in labeled else None for w in words], type=pa.string())


def parquet_table(words: list[str], release: Release, labeled: set[str] | None = None) -> pa.Table:
    word = pa.array(words, type=pa.string())
    columns = {"word": word, "length": pc.utf8_length(word).cast(pa.int16())}
    meta = {
        "multiverse.name": release.name,
        "multiverse.version": release.version,
        "multiverse.date": release.date.isoformat(),
        "multiverse.license": "CC-BY-SA-4.0",
        "multiverse.attribution": release.attribution,
        "multiverse.notices": "NOTICES.md",
        "multiverse.sort": "Unicode code point",
        "multiverse.statement": release.statement,
    }
    if release.has_lead:
        columns["lead"] = lead_array(words, release, labeled)
        meta["multiverse.lead"] = (f'"{release.marker_value}" on every row' if release.marker == "uniform"
                                   else f'"{release.per_row_value}" on some rows, empty on the rest')
    return pa.table(columns).replace_schema_metadata(meta)


def write_parquet(table: pa.Table, path: Path) -> None:
    dictionary = ["lead"] if "lead" in table.column_names else False
    pq.write_table(table, path, compression="zstd", compression_level=9, row_group_size=1_000_000,
                   use_dictionary=dictionary, write_statistics=True)


def notices_text(release: Release, universe_notices: str, more: int, has_near_members: bool) -> str:
    header = NOTICES_HEADER.format(
        name=release.name, version=release.version, source=release.source,
        source_cap=release.source[0].upper() + release.source[1:],
        source_version=release.source_version, universe_site=release.universe_site,
        more=NEAR_MEMBERS if has_near_members else (", and other strings" if more else ""),
        statement=release.statement,
        google_books=GOOGLE_BOOKS.format(name=release.name) if has_near_members else "")
    return header + universe_notices


def manifest_header(release: Release, columns: list[str]) -> dict:
    return {
        "name": release.name,
        "version": release.version,
        "date": release.date.isoformat(),
        "source": f"{release.source}, version {release.source_version}",
        "sort": "Unicode code point (the byte order of UTF-8; LC_ALL=C sort)",
        "encoding": "UTF-8, one string per line, each line ending in a line feed",
        "license": "CC-BY-SA-4.0",
        "columns": columns,
        "marker": release.marker,
    }


def build_files(contents: Contents, out: Path, release: Release) -> dict:
    """Write the list's files into `out` and return the manifest."""
    words = sort_words(contents.words)
    validate(words)
    if not is_sorted_unique(words):
        raise BuildError("the sorted list is out of order")
    out.mkdir(parents=True, exist_ok=True)

    data = text_bytes(words)
    (out / "words.txt").write_bytes(data)
    (out / "words.txt.gz").write_bytes(gzip_bytes(data))
    del data
    labeled = contents.labeled if release.marker == "per_row" else None
    write_parquet(parquet_table(words, release, labeled), out / "words.parquet")
    more = len(words) - contents.in_universe
    notices = notices_text(release, contents.notices, more, contents.has_near_members)
    (out / "NOTICES.md").write_text(notices, encoding="utf-8")

    sums = {name: sha256_file(out / name) for name in DATA_FILES}
    (out / "SHA256SUMS").write_text("".join(f"{sums[n]}  {n}\n" for n in DATA_FILES), encoding="utf-8")

    manifest = {
        **manifest_header(release, parquet_table(words[:1], release, labeled).column_names),
        "counts": shape_counts(words),
        "contents": {"in_the_ceol_universe": contents.in_universe, "more": more,
                     "near_members": contents.has_near_members},
        "files": {n: {"bytes": (out / n).stat().st_size, "sha256": sums[n]} for n in DATA_FILES},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def check_notices(out: Path) -> None:
    """Fail if the repository's copy of the built NOTICES.md has drifted."""
    built = (out / "NOTICES.md").read_bytes()
    kept = ROOT / "NOTICES.md"
    if not kept.is_file() or kept.read_bytes() != built:
        raise BuildError("the repository's NOTICES.md differs from the build's. "
                         "Review the changes and run make notices to update it.")
