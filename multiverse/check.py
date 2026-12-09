"""Checks over a finished build. `make build` runs them last, and fails if any does.

They read the files back as a user would get them and hold each one to the rules: the same
strings in every file, sorted and unique, exactly the strings of the inputs, only the allowed
files, columns, and metadata, a lead column that says what multiverse.toml says, and sums that
match. Nothing in the output may tell which input a string came from. They print counts and file
names, never strings.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

from multiverse.common import (ALLOWED_COLUMNS, ALLOWED_METADATA, DATA_FILES, DATA_FOLDER, BuildError,
                               Release, is_sorted_unique, sha256_file, string_problems)
from multiverse.site import STATIC

#: The manifest's keys. It holds aggregate counts only.
MANIFEST_KEYS = ("name", "version", "date", "source", "sort", "encoding", "license", "columns", "marker",
                 "counts", "contents", "files", "about_the_source")
ROW_GROUP = 1_000_000


def read_list(path: Path) -> list[str]:
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        raise BuildError(f"{path.name}: the last line has no line feed")
    if b"\r" in data:
        raise BuildError(f"{path.name}: carriage returns")
    return data.decode("utf-8").split("\n")[:-1]


def only_these(folder: Path, allowed: set[str], what: str) -> None:
    found = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    if found - allowed:
        raise BuildError(f"{what}: {len(found - allowed)} files that aren't part of a release")


def check_data(out: Path, release: Release, expected_rows: int | None = None) -> list[str]:
    """Check words.txt, words.txt.gz, words.parquet, and SHA256SUMS. Returns what was checked."""
    done: list[str] = []
    only_these(out, set(DATA_FOLDER), "the data folder")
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
    if ("lead" in names) != release.has_lead:
        raise BuildError("words.parquet: the lead column does not match multiverse.toml's marker")
    sizes = [pf.metadata.row_group(i).num_rows for i in range(pf.metadata.num_row_groups)]
    if any(n != ROW_GROUP for n in sizes[:-1]):
        raise BuildError("words.parquet: its row groups aren't the fixed size")
    meta = {k.decode() for k in (pf.schema_arrow.metadata or {})}
    if meta - set(ALLOWED_METADATA):
        raise BuildError(f"words.parquet: metadata keys outside the allowed set: {sorted(meta - set(ALLOWED_METADATA))}")
    table = pf.read()
    if table.column("word").to_pylist() != words:
        raise BuildError("words.parquet's word column differs from words.txt")
    if not pc.all(pc.equal(table.column("length"), pc.utf8_length(table.column("word")).cast("int16"))).as_py():
        raise BuildError("words.parquet's length column is not each string's length")
    lead = ""
    if "lead" in names:
        values = pc.unique(table.column("lead")).to_pylist()
        if release.marker == "uniform" and values != [release.marker_value]:
            raise BuildError(f"words.parquet's lead column has {len(values)} values; it must have one")
        if release.marker == "per_row" and not set(values) <= {release.per_row_value, None}:
            raise BuildError("words.parquet's lead column has values outside the per-row label")
        lead = (f'; lead is "{release.marker_value}" on every row' if release.marker == "uniform"
                else f"; lead labels {pc.sum(pc.is_valid(table.column('lead'))).as_py():,} rows")
    done.append(f"words.parquet: columns {names}, the same strings in the same order, row groups of "
                f"{ROW_GROUP:,}{lead}")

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
    if set(manifest) - set(MANIFEST_KEYS):
        raise BuildError(f"manifest.json has keys outside the allowed set: {sorted(set(manifest) - set(MANIFEST_KEYS))}")
    done.append("SHA256SUMS and manifest.json match the files")
    done.append("nothing follows an input: only the release's files, columns, and metadata keys, "
                "and one sort order")
    return done


def check_contents(out: Path, words: list[str], parts: dict[str, int]) -> list[str]:
    """words.txt is exactly the inputs' strings, merged and sorted: none missing, none added."""
    from multiverse.data import sort_words, text_bytes
    digest = hashlib.sha256(text_bytes(sort_words(words))).hexdigest()
    if digest != sha256_file(out / "words.txt"):
        raise BuildError("words.txt isn't exactly the inputs' strings")
    return ["words.txt is exactly the inputs' strings, merged: " + ", ".join(
        f"{n:,} ({name})" for name, n in parts.items())]


def check_site(site: Path, data: Path) -> list[str]:
    """The lookup shards, joined in order, are words.txt exactly, and the site has nothing else."""
    index = json.loads((site / "lookup.json").read_text(encoding="utf-8"))
    folder = site / "lookup" / index["version"]
    shards = {f"lookup/{index['version']}/{i:04d}.txt" for i in range(len(index["first"]))}
    only_these(site, {"index.html", "_headers", "lookup.json", *STATIC} | shards, "the site")
    joined = b"".join((folder / f"{i:04d}.txt").read_bytes() for i in range(len(index["first"])))
    if joined != (data / "words.txt").read_bytes():
        raise BuildError("the site's lookup shards differ from words.txt")
    for i, first in enumerate(index["first"]):
        head = (folder / f"{i:04d}.txt").read_bytes().split(b"\n", 1)[0].decode("utf-8")
        if head != first:
            raise BuildError(f"lookup shard {i}'s first string differs from the index")
    return [f"site: {len(index['first'])} lookup shards, joined, equal words.txt"]


def check_hf(hf: Path, data: Path) -> list[str]:
    """The dataset folder carries the same data files as the build, and nothing else."""
    only_these(hf, {*DATA_FILES, "SHA256SUMS", "NOTICES.md", "README.md", "LICENSE"}, "the dataset folder")
    for name in (*DATA_FILES, "SHA256SUMS", "NOTICES.md"):
        if sha256_file(hf / name) != sha256_file(data / name):
            raise BuildError(f"dataset folder: {name} differs from the build's")
    for name in ("README.md", "LICENSE"):
        if not (hf / name).exists():
            raise BuildError(f"dataset folder: {name} is missing")
    return ["dataset folder: data files identical to the build's; card and license present"]
