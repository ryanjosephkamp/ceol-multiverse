"""The text scan: no term of the local terms file in anything that is published as text.

It reads the repository's tracked files, the built site's page and scripts, the dataset card and
notices, and every commit message. The list's own files are left out: they hold strings, and
the checks on the build hold them to the inputs. A hit prints the file, the line, and the term's number in the terms
file, never the term.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from multiverse.common import ROOT, BuildError

TEXT_SUFFIXES = {".md", ".txt", ".toml", ".py", ".html", ".css", ".js", ".json", ".yml", ".yaml",
                 ".svg", ".cfg", ".ini", ""}
DATA_NAMES = {"words.txt", "words.txt.gz", "words.parquet", "SHA256SUMS", "lookup.json"}


def load_terms(path: Path) -> list[re.Pattern]:
    if not path.exists():
        raise BuildError(f"the scan's terms file is missing ({path.name}); the scan can't run")
    terms = [t.strip() for t in path.read_text(encoding="utf-8").splitlines()]
    terms = [t for t in terms if t and not t.startswith("#")]
    if not terms:
        raise BuildError("the scan's terms file has no terms")
    return [re.compile(r"(?<![A-Za-z0-9_])" + re.escape(t) + r"(?![A-Za-z0-9_])", re.IGNORECASE)
            for t in terms]


def hits(text: str, patterns: list[re.Pattern]) -> list[tuple[int, int]]:
    """(line number, term number) for every match."""
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        for i, p in enumerate(patterns, 1):
            if p.search(line):
                found.append((n, i))
    return found


def targets(dist: Path) -> list[Path]:
    tracked = subprocess.run(["git", "ls-files", "-co", "-z", "--exclude-standard"], cwd=ROOT,
                             capture_output=True)
    if tracked.returncode:
        raise BuildError("git ls-files failed, so the scan can't check the repository")
    files = [ROOT / os.fsdecode(t) for t in tracked.stdout.split(b"\0") if t]
    files += [p for p in (dist / "site").glob("*") if p.is_file()]
    files += [p for p in (dist / "hf").glob("*") if p.is_file() and p.name not in DATA_NAMES]
    return [p for p in files if p.suffix in TEXT_SUFFIXES and p.name not in DATA_NAMES and p.is_file()]


def commit_messages() -> str:
    run = subprocess.run(["git", "log", "--format=%B%n%an <%ae>"], cwd=ROOT, capture_output=True, text=True)
    if run.returncode:
        raise BuildError("git log failed, so the scan can't check the commit messages")
    return run.stdout


def scan(terms_file: Path, dist: Path) -> list[str]:
    patterns = load_terms(terms_file)
    problems, count = [], 0
    for path in targets(dist):
        count += 1
        for line, term in hits(path.read_text(encoding="utf-8"), patterns):
            shown = path.relative_to(ROOT) if ROOT in path.parents else path
            problems.append(f"{shown}:{line}: term {term}")
    for line, term in hits(commit_messages(), patterns):
        problems.append(f"commit messages:{line}: term {term}")
    if problems:
        raise BuildError("the scan found terms that must not be published:\n  " + "\n  ".join(problems))
    return [f"scan: {count} files and the commit messages, against {len(patterns)} terms, 0 hits"]
