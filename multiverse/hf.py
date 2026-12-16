"""The Hugging Face dataset folder: the card, the license, the notices, and the data files.

Data files are hard links to the build's copies where the file system allows, so the folder
costs no extra disk.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from multiverse.common import DATA_FILES, ROOT, BuildError, Release
from multiverse.site import fill, page_values


def place(src: Path, dst: Path) -> None:
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def render_card(release: Release, manifest: dict) -> str:
    if release.marker != "uniform":
        raise BuildError("the card describes the uniform lead column; reword hf/README.md for this marker")
    values = page_values(release, manifest)
    values["columns"] = ", ".join(f"`{c}`" for c in manifest["columns"])
    return fill((ROOT / "hf" / "README.md").read_text(encoding="utf-8"), values)


def build_hf(data: Path, out: Path, release: Release, manifest: dict) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name in (*DATA_FILES, "SHA256SUMS", "NOTICES.md"):
        place(data / name, out / name)
    shutil.copyfile(ROOT / "LICENSE-DATA", out / "LICENSE")
    (out / "README.md").write_text(render_card(release, manifest), encoding="utf-8")
