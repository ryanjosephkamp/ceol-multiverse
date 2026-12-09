"""Checks over a finished build. `make build` runs them last, and fails if any does.

They read the files back as a user would get them and hold each one to the rules: the same
strings in every file, sorted and unique, no string of any exclusion set, only the allowed
columns and metadata, and sums that match. They print counts and file names, never strings.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

from multiverse.common import (ALLOWED_COLUMNS, ALLOWED_METADATA, DATA_FILES, BuildError, Release,
                               excluded_counts, is_sorted_unique, sha256_file, string_problems)


def read_list(path: Path) -> list[str]:
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        raise BuildError(f"{path.name}: the last line has no line feed")
    if b"\r" in data:
        raise BuildError(f"{path.name}: carriage returns")
    return data.decode("utf-8").split("\n")[:-1]


def check_data(out: Path, release: Release, exclusions: dict[str, set[str]],
               expected_rows: int | None = None) -> list[str]:
    """Check words.txt, words.txt.gz, words.parquet, and SHA256SUMS. Returns what was checked."""
    done: list[str] = []
    words = read_list(out / "words.txt")
    if expected_rows is not None and len(words) != expected_rows:
        raise BuildError(f"words.txt has {len(words)} strings, expected {expected_rows}")
    if not is_sorted_unique(words):
        raise BuildError("words.txt is not sorted by code point, or repeats a string")
    problems = string_problems(words)
    if problems:
        raise BuildError(f"words.txt: malformed strings: {problems}")
    done.append(f"words.txt: {len(words):,} strings, sorted, unique, well formed")

    if gzip.decompress((out / "words.txt.gz").read_bytes()) != (out / "words.txt").read_bytes():
        raise BuildError("words.txt.gz does not decompress to words.txt")
    done.append("words.txt.gz: decompresses to words.txt byte for byte")

    pf = pq.ParquetFile(out / "words.parquet")
    names = pf.schema_arrow.names
    extra = [n for n in names if n not in ALLOWED_COLUMNS]
    if extra or names[:2] != ["word", "length"]:
        raise BuildError(f"words.parquet: columns {names}; allowed {list(ALLOWED_COLUMNS)}")
    if ("lead" in names) != release.marker:
        raise BuildError("words.parquet: the lead column does not match multiverse.toml's marker")
    meta = {k.decode() for k in (pf.schema_arrow.metadata or {})}
    if meta - set(ALLOWED_METADATA):
        raise BuildError(f"words.parquet: metadata keys outside the allowed set: {sorted(meta - set(ALLOWED_METADATA))}")
    table = pf.read()
    if table.column("word").to_pylist() != words:
        raise BuildError("words.parquet's word column differs from words.txt")
    if not pc.all(pc.equal(table.column("length"), pc.utf8_length(table.column("word")).cast("int16"))).as_py():
        raise BuildError("words.parquet's length column is not each string's length")
    if "lead" in names:
        values = pc.unique(table.column("lead")).to_pylist()
        if values != [release.marker_value]:
            raise BuildError(f"words.parquet's lead column has {len(values)} values; it must have one")
    done.append(f"words.parquet: columns {names}, the same strings in the same order")

    found = excluded_counts(set(words), exclusions)
    if any(found.values()):
        raise BuildError(f"excluded strings in the list: { {k: v for k, v in found.items() if v} }")
    done.append("exclusions: 0 of " + ", 0 of ".join(
        f"{len(ex):,} ({name})" for name, ex in exclusions.items()))

    sums = {}
    for line in (out / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        sums[name] = digest
    if sorted(sums) != sorted(DATA_FILES):
        raise BuildError(f"SHA256SUMS lists {sorted(sums)}")
    for name, digest in sums.items():
        if sha256_file(out / name) != digest:
            raise BuildError(f"{name} does not match SHA256SUMS")
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    if manifest["counts"]["strings"] != len(words):
        raise BuildError("manifest.json's count differs from words.txt")
    done.append("SHA256SUMS and manifest.json match the files")
    return done


def check_site(site: Path, data: Path) -> list[str]:
    """The lookup shards, joined in order, are words.txt exactly."""
    index = json.loads((site / "lookup.json").read_text(encoding="utf-8"))
    folder = site / "lookup" / index["version"]
    joined = b"".join((folder / f"{i:04d}.txt").read_bytes() for i in range(len(index["first"])))
    if joined != (data / "words.txt").read_bytes():
        raise BuildError("the site's lookup shards differ from words.txt")
    for i, first in enumerate(index["first"]):
        head = (folder / f"{i:04d}.txt").read_bytes().split(b"\n", 1)[0].decode("utf-8")
        if head != first:
            raise BuildError(f"lookup shard {i}'s first string differs from the index")
    return [f"site: {len(index['first'])} lookup shards, joined, equal words.txt"]


def check_hf(hf: Path, data: Path) -> list[str]:
    """The dataset folder carries the same data files as the build."""
    for name in (*DATA_FILES, "SHA256SUMS", "NOTICES.md"):
        if sha256_file(hf / name) != sha256_file(data / name):
            raise BuildError(f"dataset folder: {name} differs from the build's")
    for name in ("README.md", "LICENSE"):
        if not (hf / name).exists():
            raise BuildError(f"dataset folder: {name} is missing")
    return ["dataset folder: data files identical to the build's; card and license present"]
