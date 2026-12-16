"""The one-page site: the page filled in from the manifest, and the list cut into lookup shards.

A lookup reads `lookup.json` (the first string of each shard) and then the one shard
that could hold the string, about 64 KB, never the whole list.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
from html import escape
from pathlib import Path

from multiverse.common import ROOT, BuildError, Release

SHARD_BYTES = 64 * 1024
STATIC = ("styles.css", "app.js", "favicon.svg")


def shard(data: bytes, limit: int = SHARD_BYTES) -> list[bytes]:
    """Cut a newline-terminated list into pieces of about `limit` bytes, at line ends."""
    pieces, start = [], 0
    while start < len(data):
        end = start + limit
        if end >= len(data):
            end = len(data)
        else:
            end = data.index(b"\n", end - 1) + 1
        pieces.append(data[start:end])
        start = end
    return pieces


def head_script_hash(page: str) -> str:
    """The CSP hash of the page's one inline script, the theme snippet in its head."""
    inline = re.findall(r"<script>(.*?)</script>", page, re.S)
    if len(inline) != 1:
        raise BuildError(f"the page has {len(inline)} inline scripts; the CSP allows exactly one")
    return "sha256-" + base64.b64encode(hashlib.sha256(inline[0].encode("utf-8")).digest()).decode()


def megabytes(n: int) -> str:
    return f"{n / 1_000_000:.1f} MB"


def millions(n: int) -> str:
    return f"{n / 1e6:.1f} million"


def fill(template: str, values: dict[str, str]) -> str:
    out = re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], template)
    if "{{" in out:
        raise BuildError("the page template has a value the build doesn't fill")
    return out


def near_members_sentence(contents: dict) -> str:
    """What the strings beyond the CEOL Universe are, in one sentence (plain text)."""
    if not contents["more"]:
        return ""
    more = f"{contents['more']:,}"
    if contents["near_members"]:
        return (f"It adds {more} more, nearly all of them near-members: strings that turn up in Google "
                f"Books 2020 and fit the CEOL Universe's grammar for an English word, but that it doesn't "
                "hold. A random sample of them is mostly scanning errors, run-together words, "
                "misspellings, names, and words from other languages.")
    return f"It adds {more} more."


def page_values(release: Release, manifest: dict) -> dict[str, str]:
    """The page's and the card's values, as plain text. The page escapes them."""
    counts, files = manifest["counts"], manifest["files"]
    about = manifest.get("about_the_source", {})
    contents = manifest["contents"]
    values = {
        "name": release.name,
        "version": release.version,
        "date_text": release.date_text,
        "date_iso": release.date.isoformat(),
        "count": f"{counts['strings']:,}",
        "plain": f"{counts['letters_a_to_z_only']:,}",
        "spaced": f"{counts['with_a_space']:,}",
        "apostrophe": f"{counts['with_an_apostrophe']:,}",
        "hyphen": f"{counts['with_a_hyphen']:,}",
        "accented": f"{counts['with_a_non_ascii_letter']:,}",
        "shortest": str(counts["shortest"]),
        "longest": str(counts["longest"]),
        "listed_rounded": millions(about.get("in_published_lists", 0)),
        "universe_count": f"{contents['in_the_ceol_universe']:,}",
        "more_count": f"{contents['more']:,}",
        "near_members": near_members_sentence(contents),
        "statement": release.statement,
        "lead_value": release.marker_value,
        "source_version": release.source_version,
        "gz_url": release.hf_file_url("words.txt.gz"),
        "txt_url": release.hf_file_url("words.txt"),
        "parquet_url": release.hf_file_url("words.parquet"),
        "sums_url": release.hf_file_url("SHA256SUMS"),
        "notices_url": release.hf_file_url("NOTICES.md").replace("?download=true", ""),
        "gz_size": megabytes(files["words.txt.gz"]["bytes"]),
        "txt_size": megabytes(files["words.txt"]["bytes"]),
        "parquet_size": megabytes(files["words.parquet"]["bytes"]),
        "hf_url": f"https://huggingface.co/datasets/{release.hf_repo}",
        "github_url": f"https://github.com/{release.github_repo}",
        "universe_site": release.universe_site,
        "site_url": release.site_url,
        "lookup_version": f"v{release.version}",
    }
    return values


def build_site(data: Path, out: Path, release: Release, manifest: dict) -> None:
    if release.marker != "uniform":
        raise BuildError("the page describes the uniform lead column; reword site/index.html for this marker")
    if out.exists():
        shutil.rmtree(out)
    folder = out / "lookup" / f"v{release.version}"
    folder.mkdir(parents=True)
    pieces = shard((data / "words.txt").read_bytes())
    if len(pieces) > 9999:
        raise BuildError("more than 9,999 lookup shards")
    first = []
    for i, piece in enumerate(pieces):
        (folder / f"{i:04d}.txt").write_bytes(piece)
        first.append(piece.split(b"\n", 1)[0].decode("utf-8"))
    index = {"version": f"v{release.version}", "count": manifest["counts"]["strings"], "first": first}
    (out / "lookup.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")),
                                     encoding="utf-8")
    template = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    typeset = lambda v: v.replace("'", "\u2019")
    values = {k: escape(typeset(v) if k in ("statement", "near_members") else v, quote=True)
              for k, v in page_values(release, manifest).items()}
    page = fill(template, values)
    (out / "index.html").write_text(page, encoding="utf-8")
    headers = (ROOT / "site" / "_headers").read_text(encoding="utf-8")
    (out / "_headers").write_text(fill(headers, {"head_script_hash": head_script_hash(page)}), encoding="utf-8")
    for name in STATIC:
        shutil.copyfile(ROOT / "site" / name, out / name)
