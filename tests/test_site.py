"""The page's colors, its credit row, and the scan's matching."""

from __future__ import annotations

import re
import subprocess

import pytest

from multiverse.common import ROOT, BuildError
from multiverse.scan import hits, load_terms, scan, targets

CSS = (ROOT / "site" / "styles.css").read_text(encoding="utf-8")
PAGE = (ROOT / "site" / "index.html").read_text(encoding="utf-8")


def tokens(block: str) -> dict[str, str]:
    return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-f]{6})", block))


def luminance(hex_color: str) -> float:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def themes() -> dict[str, dict[str, str]]:
    light = tokens(CSS.split("@media")[0])
    dark_blocks = re.findall(r':root\[data-theme="dark"\] \{(.*?)\}', CSS, re.S)
    system_dark = re.findall(r':root:not\(\[data-theme="light"\]\) \{(.*?)\}', CSS, re.S)
    assert dark_blocks and system_dark
    assert tokens(dark_blocks[0]) == tokens(system_dark[0]), "the two dark blocks differ"
    return {"light": light, "dark": tokens(dark_blocks[0])}


def test_text_colors_read_at_4_5_to_1():
    for name, t in themes().items():
        for fg in ("ink", "ink-2", "faint", "accent", "found"):
            for bg in ("bg", "surface"):
                assert contrast(t[fg], t[bg]) >= 4.5, (name, fg, bg)
        assert contrast(t["on-accent"], t["accent-fill"]) >= 4.5, name
        assert contrast(t["bg"], t["ink"]) >= 4.5, name


def test_credit_row_is_the_template_s():
    template = ROOT.parent / "constitutions" / "templates" / "site-footer" / "footer.html"
    for href in ("https://ryanjosephkamp.github.io/", "https://github.com/ryanjosephkamp/",
                 "https://www.linkedin.com/in/ryanjosephkamp/", "https://x.com/ryanjosephkamp",
                 "https://m.youtube.com/@RyanJosephKamp", "https://github.com/sponsors/ryanjosephkamp"):
        assert f'href="{href}"' in PAGE
    assert "Sponsor on GitHub" in PAGE and "Made by <a" in PAGE
    if template.exists():
        block = re.search(r'<div class="site-credit">.*?\n</div>', template.read_text(encoding="utf-8"), re.S)
        squash = lambda s: re.sub(r"\s+", " ", s)  # noqa: E731
        assert squash(block.group(0)) in squash(PAGE)


def test_page_has_one_inline_script_and_no_outside_requests():
    assert len(re.findall(r"<script>", PAGE)) == 1
    assert not re.search(r'<(script|link)[^>]+(src|href)="https?://', PAGE)
    js = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
    assert not re.search(r"fetch\(\s*[\"'`]https?://", js)


def test_scan_matches_whole_words_case_insensitively(tmp_path):
    terms = tmp_path / "terms.txt"
    terms.write_text("# a comment\nfoo\nBar baz\n", encoding="utf-8")
    patterns = load_terms(terms)
    assert hits("a FOO here\nfoobar\nbar baz!\n", patterns) == [(1, 1), (3, 2)]


def test_scan_requires_terms(tmp_path):
    terms = tmp_path / "terms.txt"
    terms.write_text("\n  # only a comment\n  \n", encoding="utf-8")
    with pytest.raises(BuildError, match="no terms"):
        load_terms(terms)


def test_scan_reads_git_paths_and_fails_on_missing_history(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setattr("multiverse.scan.ROOT", repo)
    names = ["test settings.ini", "with\na newline.md", "Makefile", ".gitignore", "_headers", "test.yml"]
    for name in names:
        (repo / name).write_text("", encoding="utf-8")

    def git(cmd, **kwargs):
        if cmd[:2] == ["git", "ls-files"]:
            assert "-z" in cmd
            return subprocess.CompletedProcess(cmd, 0, ("\0".join(names) + "\0").encode())
        assert cmd[:2] == ["git", "log"]
        return subprocess.CompletedProcess(cmd, 1, "")

    monkeypatch.setattr(subprocess, "run", git)
    assert set(targets(tmp_path / "dist")) == {repo / name for name in names}
    terms = tmp_path / "terms.txt"
    terms.write_text("example\n", encoding="utf-8")
    with pytest.raises(BuildError, match="git log failed"):
        scan(terms, tmp_path / "dist")
