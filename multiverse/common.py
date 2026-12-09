"""Configuration, hashing, and the rules every string on the list must meet."""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import re
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent

#: The Parquet columns a release may carry. Each is computed from the string itself, except
#: `lead`, which has one value on every row. Nothing else, and never a per-row source.
ALLOWED_COLUMNS = ("word", "length", "lead")

#: The Parquet metadata keys a release may carry.
ALLOWED_METADATA = ("ARROW:schema", "multiverse.name", "multiverse.version", "multiverse.date",
                    "multiverse.license", "multiverse.attribution", "multiverse.notices",
                    "multiverse.sort")

DATA_FILES = ("words.txt", "words.txt.gz", "words.parquet")


class BuildError(Exception):
    """A rule failed. The message gives counts, never the strings."""


@dataclass(frozen=True)
class Release:
    name: str
    version: str
    date: dt.date
    hf_repo: str
    hf_revision: str
    github_repo: str
    site_url: str
    universe_site: str
    source: str
    source_version: str
    marker: bool
    marker_value: str

    @property
    def date_text(self) -> str:
        """The date in US style: December 9, 2026."""
        return f"{self.date:%B} {self.date.day}, {self.date.year}"

    @property
    def attribution(self) -> str:
        return (f"{self.name}, version {self.version} ({self.date_text}), by Ryan Kamp, licensed CC BY-SA "
                f"4.0. Its strings are those of {self.source}, version {self.source_version} (CC BY-SA 4.0), "
                f"whose sources are credited in NOTICES.md.")

    def hf_file_url(self, name: str) -> str:
        return (f"https://huggingface.co/datasets/{self.hf_repo}/resolve/{self.hf_revision}/{name}"
                f"?download=true")


def load_release(path: Path = ROOT / "multiverse.toml") -> Release:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return Release(
        name=raw["name"], version=str(raw["version"]), date=dt.date.fromisoformat(raw["date"]),
        hf_repo=raw["hf_repo"], hf_revision=raw["hf_revision"], github_repo=raw["github_repo"],
        site_url=raw["site_url"], universe_site=raw["universe_site"], source=raw["source"],
        source_version=raw["source_version"], marker=bool(raw["marker"]),
        marker_value=raw["marker_value"])


def load_inputs(path: Path) -> dict:
    if not path.exists():
        raise BuildError(f"{path} is missing: copy inputs.example.toml to inputs.toml and fill it in")
    return tomllib.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check_pin(path: Path, sha256: str | None, what: str) -> None:
    if not path.exists():
        raise BuildError(f"{what}: {path} is missing")
    if sha256 and sha256_file(path) != sha256:
        raise BuildError(f"{what}: {path} does not match its pinned sha256")


def read_strings(path: Path, column: str | None = None) -> list[str]:
    """A Parquet or CSV file's column, or a text file's lines."""
    if path.suffix == ".parquet":
        return pq.read_table(path, columns=[column or "word"]).column(0).to_pylist()
    if path.suffix == ".csv":
        with open(path, newline="", encoding="utf-8") as f:
            return [row[column or "word"] for row in csv.DictReader(f)]
    return [line.rstrip("\r\n") for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_exclusions(inputs: dict) -> dict[str, set[str]]:
    """Every exclusion file named in the inputs, checked against its pin and its row count."""
    out: dict[str, set[str]] = {}
    for item in inputs.get("exclude", []):
        path = Path(item["path"])
        check_pin(path, item.get("sha256"), item["name"])
        strings = read_strings(path, item.get("column"))
        if "rows" in item and len(strings) != item["rows"]:
            raise BuildError(f"{item['name']}: {len(strings)} rows, expected {item['rows']}")
        out[item["name"]] = set(strings)
    if not out:
        raise BuildError("the inputs name no exclusion files")
    return out


# The shape of an acceptable string: no control or format characters, no line or paragraph
# separators, no whitespace but single inner spaces, and only Basic Multilingual Plane characters
# (so a browser's string order matches the file's order).
_BAD_SPACE = re.compile(r"^\s|\s$|\s\s|[^\S ]")


def string_problems(words: list[str]) -> dict[str, int]:
    """Counts of strings that break a rule. Empty when every string is acceptable."""
    problems = {"empty": 0, "not NFC": 0, "control or format character": 0, "bad whitespace": 0,
                "outside the BMP": 0, "non-ASCII character that is not a letter": 0}
    for w in words:
        if w is None or w == "":
            problems["empty"] += 1
            continue
        if not unicodedata.is_normalized("NFC", w):
            problems["not NFC"] += 1
        if _BAD_SPACE.search(w):
            problems["bad whitespace"] += 1
        if any(unicodedata.category(c)[0] in "CZ" and c != " " for c in w):
            problems["control or format character"] += 1
        if any(ord(c) > 0xFFFF for c in w):
            problems["outside the BMP"] += 1
        if any(ord(c) > 127 and not unicodedata.category(c).startswith("L") for c in w):
            problems["non-ASCII character that is not a letter"] += 1
    return {k: v for k, v in problems.items() if v}


def excluded_counts(words: list[str] | set[str], exclusions: dict[str, set[str]]) -> dict[str, int]:
    """How many strings of each exclusion set are in `words`."""
    present = words if isinstance(words, set) else set(words)
    return {name: len(present & ex) for name, ex in exclusions.items()}


def is_sorted_unique(words: list[str]) -> bool:
    """True when every string is greater than the one before it, by Unicode code point."""
    return all(a < b for a, b in zip(words, words[1:]))


def shape_counts(words: list[str]) -> dict[str, int]:
    """Counts computed from the strings alone."""
    plain = re.compile(r"[a-z]+")
    counts = {"strings": len(words), "letters_a_to_z_only": 0, "with_a_space": 0, "with_a_hyphen": 0,
              "with_an_apostrophe": 0, "with_a_non_ascii_letter": 0}
    shortest, longest = None, 0
    for w in words:
        if plain.fullmatch(w):
            counts["letters_a_to_z_only"] += 1
        if " " in w:
            counts["with_a_space"] += 1
        if "-" in w:
            counts["with_a_hyphen"] += 1
        if "'" in w:
            counts["with_an_apostrophe"] += 1
        if any(ord(c) > 127 for c in w):
            counts["with_a_non_ascii_letter"] += 1
        n = len(w)
        longest = max(longest, n)
        shortest = n if shortest is None else min(shortest, n)
    counts["shortest"] = shortest or 0
    counts["longest"] = longest
    return counts
