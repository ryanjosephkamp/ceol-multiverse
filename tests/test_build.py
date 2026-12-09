"""The build on small lists: order, file formats, exclusions, columns, and same bytes twice."""

from __future__ import annotations

import dataclasses
import gzip
import json
import subprocess

import pyarrow.parquet as pq
import pytest

from multiverse.check import check_data, check_hf, check_site
from multiverse.common import BuildError, load_release, shape_counts, string_problems
from multiverse.data import build_files, sort_words
from multiverse.hf import build_hf
from multiverse.site import build_site, shard

WORDS = ["zebra", "apple", "œuvre", "o'clock", "well-being", "ice cream", "éclair", "a", "apples",
         "naïve", "zoo", "aardvark", "'tis"]
NOTICES = "# NOTICES: the source\n\nA notice.\n"


@pytest.fixture
def release():
    return load_release()


def build(tmp_path, release, words=WORDS, exclusions=None, name="data"):
    exclusions = exclusions if exclusions is not None else {"held back": {"qqqq"}}
    return build_files(list(words), tmp_path / name, release, exclusions, NOTICES)


def test_sort_is_code_point_order():
    words = sort_words(WORDS)
    assert words == sorted(WORDS, key=lambda w: [ord(c) for c in w])
    assert words == sorted(WORDS, key=lambda w: w.encode("utf-8"))
    assert words[0] == "'tis" and words[-1] == "œuvre"


def test_sort_matches_c_locale_sort(tmp_path):
    data = "\n".join(WORDS) + "\n"
    run = subprocess.run(["sort"], input=data.encode(), capture_output=True, env={"LC_ALL": "C"})
    assert run.stdout.decode().splitlines() == sort_words(WORDS)


def test_files(tmp_path, release):
    manifest = build(tmp_path, release)
    out = tmp_path / "data"
    text = (out / "words.txt").read_text(encoding="utf-8")
    assert text.endswith("\n") and text.splitlines() == sort_words(WORDS)
    assert gzip.decompress((out / "words.txt.gz").read_bytes()) == (out / "words.txt").read_bytes()
    table = pq.read_table(out / "words.parquet")
    assert table.column_names == ["word", "length"]
    assert table.column("word").to_pylist() == sort_words(WORDS)
    assert table.column("length").to_pylist() == [len(w) for w in sort_words(WORDS)]
    meta = {k.decode() for k in table.schema.metadata}
    assert not any(k.startswith("ceol.") for k in meta)
    assert manifest["counts"]["strings"] == len(WORDS)
    assert (out / "NOTICES.md").read_text(encoding="utf-8").endswith(NOTICES)
    assert check_data(out, release, {"held back": {"qqqq"}}, len(WORDS))


def test_same_bytes_twice(tmp_path, release):
    build(tmp_path, release, name="one")
    build(tmp_path, release, words=list(reversed(WORDS)), name="two")
    for name in ("words.txt", "words.txt.gz", "words.parquet", "SHA256SUMS", "NOTICES.md", "manifest.json"):
        assert (tmp_path / "one" / name).read_bytes() == (tmp_path / "two" / name).read_bytes(), name


def test_an_excluded_string_fails_the_build(tmp_path, release):
    with pytest.raises(BuildError) as e:
        build(tmp_path, release, exclusions={"held back": {"zoo", "qqqq"}})
    assert "held back" in str(e.value) and "zoo" not in str(e.value)


def test_the_check_catches_an_excluded_string_in_built_files(tmp_path, release):
    build(tmp_path, release)
    with pytest.raises(BuildError):
        check_data(tmp_path / "data", release, {"later list": {"apple"}})


def test_the_check_catches_an_extra_column(tmp_path, release):
    build(tmp_path, release)
    out = tmp_path / "data"
    table = pq.read_table(out / "words.parquet")
    table = table.append_column("sources", table.column("word"))
    pq.write_table(table, out / "words.parquet")
    with pytest.raises(BuildError):
        check_data(out, release, {})


def test_the_check_catches_a_changed_file(tmp_path, release):
    build(tmp_path, release)
    out = tmp_path / "data"
    (out / "words.txt").write_text("apple\nzebra\n", encoding="utf-8")
    with pytest.raises(BuildError):
        check_data(out, release, {})


@pytest.mark.parametrize("bad", ["", " apple", "apple ", "ice  cream", "tab\there", "line\nbreak",
                                 "café", "zero​width", "no break", "emoji\U0001f600",
                                 "dot·mid"])
def test_malformed_strings_fail(tmp_path, release, bad):
    assert string_problems([bad])
    with pytest.raises(BuildError):
        build(tmp_path, release, words=WORDS + [bad])


def test_duplicates_fail(tmp_path, release):
    with pytest.raises(BuildError):
        build(tmp_path, release, words=WORDS + ["apple"])


def test_the_marker_column(tmp_path, release):
    marked = dataclasses.replace(release, marker=True)
    build(tmp_path, marked)
    table = pq.read_table(tmp_path / "data" / "words.parquet")
    assert table.column_names == ["word", "length", "lead"]
    assert set(table.column("lead").to_pylist()) == {release.marker_value}
    assert check_data(tmp_path / "data", marked, {})
    with pytest.raises(BuildError):
        check_data(tmp_path / "data", release, {})


def test_shape_counts():
    c = shape_counts(WORDS)
    assert c["strings"] == 13
    assert c["with_a_space"] == 1 and c["with_a_hyphen"] == 1 and c["with_an_apostrophe"] == 2
    assert c["with_a_non_ascii_letter"] == 3
    assert c["letters_a_to_z_only"] == 6
    assert (c["shortest"], c["longest"]) == (1, 10)


def test_shards_join_to_the_list():
    data = ("\n".join(f"word{i:05d}" for i in range(5000)) + "\n").encode()
    pieces = shard(data, 1000)
    assert b"".join(pieces) == data
    assert all(p.endswith(b"\n") for p in pieces)
    assert all(len(p) < 1000 + 20 for p in pieces)


def test_site_and_dataset_folder(tmp_path, release):
    manifest = build(tmp_path, release)
    manifest["about_the_source"] = {"in_published_lists": 4}
    data = tmp_path / "data"
    (data / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    build_site(data, tmp_path / "site", release, manifest)
    build_hf(data, tmp_path / "hf", release, manifest)
    assert check_site(tmp_path / "site", data)
    assert check_hf(tmp_path / "hf", data)
    page = (tmp_path / "site" / "index.html").read_text(encoding="utf-8")
    assert "{{" not in page and "13" in page
    card = (tmp_path / "hf" / "README.md").read_text(encoding="utf-8")
    assert card.startswith("---\nlicense: cc-by-sa-4.0\n") and "{{" not in card
    headers = (tmp_path / "site" / "_headers").read_text(encoding="utf-8")
    assert "'sha256-" in headers
