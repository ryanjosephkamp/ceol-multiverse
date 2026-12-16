"""Checks over a finished build. `make build` runs them last, and fails if any does.

They read the files back as a user would get them and hold each one to the rules: the same
strings in every file, sorted and unique, exactly the strings of the inputs, only the allowed
files, columns, and metadata, a lead column that says what multiverse.toml says, and sums that
match. Nothing in the output may tell which input a string came from. They print counts and file
names, never strings.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

from multiverse.common import (ALLOWED_COLUMNS, ALLOWED_METADATA, DATA_FILES, DATA_FOLDER, ROOT, BuildError,
                               Release, is_sorted_unique, load_release, sha256_file, shape_counts,
                               string_problems)
from multiverse.data import Contents, manifest_header, parquet_table
from multiverse.hf import render_card
from multiverse.site import STATIC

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


def check_manifest(out: Path, release: Release, columns: list[str], words: list[str], sums: dict) -> None:
    """Verify the file records and counts that can be checked without the inputs."""
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise BuildError("manifest.json must be an object")
    counts = manifest.pop("counts", None)
    if counts != shape_counts(words) or any(type(n) is not int for n in counts.values()):
        raise BuildError("manifest.json counts differ from words.txt")
    records = manifest.pop("files", None)
    files = {n: {"bytes": (out / n).stat().st_size, "sha256": sums[n]} for n in DATA_FILES}
    if records != files or any(type(f["bytes"]) is not int for f in records.values()):
        raise BuildError("manifest.json file records differ from the data files")
    contents = manifest.pop("contents", None)
    if (not isinstance(contents, dict) or set(contents) != {"in_the_ceol_universe", "more", "near_members"}
            or type(contents["near_members"]) is not bool
            or any(type(contents[k]) is not int or contents[k] < 0 for k in ("in_the_ceol_universe", "more"))
            or contents["in_the_ceol_universe"] + contents["more"] != len(words)):
        raise BuildError("manifest.json has invalid contents")
    if "about_the_source" in manifest:
        about = manifest.pop("about_the_source")
        if (not isinstance(about, dict) or set(about) != {"in_published_lists"}
                or type(about["in_published_lists"]) is not int
                or not 0 <= about["in_published_lists"] <= contents["in_the_ceol_universe"]):
            raise BuildError("manifest.json has invalid source counts")
    if manifest != manifest_header(release, columns):
        raise BuildError("manifest.json has unexpected keys or incorrect release information")


def check_source(out: Path, contents: Contents, about: dict) -> None:
    """Check the release's source aggregates against the pinned inputs."""
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    expected = {"in_the_ceol_universe": contents.in_universe, "more": len(contents.words) - contents.in_universe,
                "near_members": contents.has_near_members}
    if manifest.get("contents") != expected or manifest.get("about_the_source") != about:
        raise BuildError("manifest.json source aggregates differ from the inputs")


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
    if any(n != ROW_GROUP for n in sizes[:-1]) or (sizes and not 0 < sizes[-1] <= ROW_GROUP):
        raise BuildError("words.parquet: its row groups aren't the fixed size")
    expected = parquet_table([], release, set()).schema
    # The footer also stores a serialized Arrow schema, separate from the visible fields.
    meta = {**expected.metadata, b"ARROW:schema": base64.b64encode(expected.serialize().to_pybytes())}
    if (not pf.schema_arrow.equals(expected, check_metadata=True) or pf.metadata.metadata != meta
            or any(k.decode() not in ALLOWED_METADATA for k in meta)):
        raise BuildError("words.parquet: schema or metadata differs from the release")
    table = pf.read()
    if table.column("word").to_pylist() != words:
        raise BuildError("words.parquet's word column differs from words.txt")
    lengths = table.column("length")
    expected_lengths = pc.utf8_length(table.column("word")).cast("int16")
    if lengths.null_count or not pc.all(pc.equal(lengths, expected_lengths)).as_py():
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
    check_manifest(out, release, names, words, sums)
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


def check_hf(hf: Path, data: Path, release: Release | None = None) -> list[str]:
    """The dataset folder carries the same data files as the build, and nothing else."""
    only_these(hf, {*DATA_FILES, "SHA256SUMS", "NOTICES.md", "README.md", "LICENSE"}, "the dataset folder")
    for name in (*DATA_FILES, "SHA256SUMS", "NOTICES.md"):
        if sha256_file(hf / name) != sha256_file(data / name):
            raise BuildError(f"dataset folder: {name} differs from the build's")
    manifest = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    card = render_card(release or load_release(), manifest).encode("utf-8")
    for name, expected in (("README.md", card), ("LICENSE", (ROOT / "LICENSE-DATA").read_bytes())):
        if not (hf / name).is_file() or (hf / name).read_bytes() != expected:
            raise BuildError(f"dataset folder: {name} is missing or differs from the release")
    return ["dataset folder: the data files, card, and license match the release"]
