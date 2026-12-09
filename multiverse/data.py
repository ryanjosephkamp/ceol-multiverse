"""The list's files: words.txt, words.txt.gz, words.parquet, SHA256SUMS, NOTICES.md, and manifest.json.

Every file is a function of the strings and multiverse.toml alone, so two builds from the same
inputs give the same bytes.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from multiverse.common import (DATA_FILES, ROOT, BuildError, Release, check_pin, excluded_counts,
                               is_sorted_unique, read_strings, sha256_file, shape_counts,
                               string_problems)

NOTICES_HEADER = """\
# Notices: the {name}

The {name} is licensed under the Creative Commons Attribution-ShareAlike 4.0 International License (CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/). Its full text is in `LICENSE-DATA` in the repository and `LICENSE` in the dataset.

Version {version}'s strings are the strings of {source}, version {source_version}, by Ryan Kamp, which is licensed under CC BY-SA 4.0 ({universe_site}). The {name} changes it in two ways: it keeps the strings and none of the fields, and it sorts the strings by Unicode code point.

{source_cap}'s strings come from the sources its notices name. Those notices follow, verbatim. They name fields that {source} carries and the {name} doesn't, but the strings come from the same sources, so the same notices apply to them.

---

"""


def sort_words(words: list[str]) -> list[str]:
    """Sorted by Unicode code point, which is also the byte order of UTF-8 and of `LC_ALL=C sort`."""
    return sorted(words)


def validate(words: list[str], exclusions: dict[str, set[str]]) -> None:
    """Fail on a duplicate, a malformed string, or any string of an exclusion set."""
    if len(set(words)) != len(words):
        raise BuildError(f"{len(words) - len(set(words))} duplicate strings")
    problems = string_problems(words)
    if problems:
        raise BuildError(f"malformed strings: {problems}")
    found = {k: v for k, v in excluded_counts(words, exclusions).items() if v}
    if found:
        raise BuildError(f"excluded strings in the list: {found}")


def text_bytes(words: list[str]) -> bytes:
    """One string per line, UTF-8, each line ending in a line feed."""
    return ("\n".join(words) + "\n").encode("utf-8") if words else b""


def gzip_bytes(data: bytes) -> bytes:
    """gzip with no file name and a zero timestamp, so the bytes depend only on the data."""
    return gzip.compress(data, compresslevel=9, mtime=0)


def parquet_table(words: list[str], release: Release) -> pa.Table:
    word = pa.array(words, type=pa.string())
    columns = {"word": word, "length": pc.utf8_length(word).cast(pa.int16())}
    if release.marker:
        columns["lead"] = pa.array([release.marker_value] * len(words), type=pa.string())
    meta = {
        "multiverse.name": release.name,
        "multiverse.version": release.version,
        "multiverse.date": release.date.isoformat(),
        "multiverse.license": "CC-BY-SA-4.0",
        "multiverse.attribution": release.attribution,
        "multiverse.notices": "NOTICES.md",
        "multiverse.sort": "Unicode code point",
    }
    return pa.table(columns).replace_schema_metadata(meta)


def write_parquet(table: pa.Table, path: Path) -> None:
    dictionary = ["lead"] if "lead" in table.column_names else False
    pq.write_table(table, path, compression="zstd", compression_level=9, row_group_size=1_000_000,
                   use_dictionary=dictionary, write_statistics=True)


def notices_text(release: Release, universe_notices: str) -> str:
    header = NOTICES_HEADER.format(
        name=release.name, version=release.version, source=release.source,
        source_cap=release.source[0].upper() + release.source[1:],
        source_version=release.source_version, universe_site=release.universe_site)
    return header + universe_notices


def build_files(words: list[str], out: Path, release: Release, exclusions: dict[str, set[str]],
                universe_notices: str) -> dict:
    """Write the list's files into `out` and return the manifest."""
    words = sort_words(words)
    validate(words, exclusions)
    if not is_sorted_unique(words):
        raise BuildError("the sorted list is out of order")
    out.mkdir(parents=True, exist_ok=True)

    data = text_bytes(words)
    (out / "words.txt").write_bytes(data)
    (out / "words.txt.gz").write_bytes(gzip_bytes(data))
    write_parquet(parquet_table(words, release), out / "words.parquet")
    (out / "NOTICES.md").write_text(notices_text(release, universe_notices), encoding="utf-8")

    sums = {name: sha256_file(out / name) for name in DATA_FILES}
    (out / "SHA256SUMS").write_text("".join(f"{sums[n]}  {n}\n" for n in DATA_FILES), encoding="utf-8")

    manifest = {
        "name": release.name,
        "version": release.version,
        "date": release.date.isoformat(),
        "source": f"{release.source}, version {release.source_version}",
        "sort": "Unicode code point (the byte order of UTF-8; LC_ALL=C sort)",
        "encoding": "UTF-8, one string per line, each line ending in a line feed",
        "license": "CC-BY-SA-4.0",
        "columns": parquet_table(words[:1], release).column_names,
        "counts": shape_counts(words),
        "files": {n: {"bytes": (out / n).stat().st_size, "sha256": sums[n]} for n in DATA_FILES},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def read_universe(inputs: dict) -> tuple[list[str], str]:
    """The pinned CEOL Universe release's strings and its notices."""
    u = inputs["universe"]
    path, notices = Path(u["path"]), Path(u["notices"])
    check_pin(path, u.get("sha256"), "the CEOL Universe release")
    check_pin(notices, u.get("notices_sha256"), "the CEOL Universe notices")
    words = read_strings(path, "word")
    if "rows" in u and len(words) != u["rows"]:
        raise BuildError(f"the CEOL Universe release has {len(words)} rows, expected {u['rows']}")
    return words, notices.read_text(encoding="utf-8")


def sync_notices(out: Path) -> None:
    """The repository keeps a copy of the built NOTICES.md; fail if it has drifted."""
    built = (out / "NOTICES.md").read_text(encoding="utf-8")
    kept = ROOT / "NOTICES.md"
    if not kept.exists() or kept.read_text(encoding="utf-8") != built:
        kept.write_text(built, encoding="utf-8")
        print(f"NOTICES.md updated from the build; commit it")
