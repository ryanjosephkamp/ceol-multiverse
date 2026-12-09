"""The build on small lists: order, file formats, inputs, columns, the marker, and same bytes twice."""

from __future__ import annotations

import dataclasses
import gzip
import json
import subprocess

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from multiverse.check import check_contents, check_data, check_hf, check_site
from multiverse.common import BuildError, load_release, shape_counts, string_problems
from multiverse.data import Contents, build_files, gather, sort_words
from multiverse.hf import build_hf
from multiverse.site import build_site, shard

WORDS = ["zebra", "apple", "œuvre", "o'clock", "well-being", "ice cream", "éclair", "a", "apples",
         "naïve", "zoo", "aardvark", "'tis"]
NOTICES = "# NOTICES: the source\n\nA notice.\n"
UNIVERSE = ["apple", "zebra", "a", "éclair", "zoo", "aardvark", "naïve", "œuvre"]


@pytest.fixture
def release():
    return load_release()


def contents(words=WORDS, in_universe=None, near=False, labeled=None):
    words = list(words)
    return Contents(words=words, notices=NOTICES, in_universe=len(words) if in_universe is None else in_universe,
                    near_members_added=0, has_near_members=near, parts={"all": len(words)}, labeled=labeled)


def build(tmp_path, release, words=WORDS, name="data", **kw):
    return build_files(contents(words, **kw), tmp_path / name, release)


def write_inputs(tmp_path, near=True, candidates=None):
    """Small input files in each format the build reads, and the inputs table naming them."""
    d = tmp_path / "in"
    d.mkdir(exist_ok=True)
    pq.write_table(pa.table({"word": ["apple", "zebra", "a", "éclair"]}), d / "release.parquet")
    (d / "NOTICES.md").write_text(NOTICES, encoding="utf-8")
    pq.write_table(pa.table({"word": ["zoo", "apples", "aardvark"], "flag": [True, False, True]}),
                   d / "flagged.parquet")
    (d / "more.csv").write_text("word,other\nnaïve,x\nœuvre,y\n", encoding="utf-8")
    (d / "own.txt").write_text("'tis\nice cream\napples\n", encoding="utf-8")
    pq.write_table(pa.table({"word": candidates or UNIVERSE}),
                   d / "candidates.parquet")
    pq.write_table(pa.table({"word": ["apple", "o'clock", "well-being", "'tis"]}), d / "near.parquet")
    inputs = {
        "universe": {"path": str(d / "release.parquet"), "rows": 4, "notices": str(d / "NOTICES.md")},
        "include": [
            {"name": "flagged", "path": str(d / "flagged.parquet"), "column": "word", "keep": "flag",
             "rows": 2, "part_of_universe": True},
            {"name": "more", "path": str(d / "more.csv"), "column": "word", "rows": 2, "part_of_universe": True},
            {"name": "own", "path": str(d / "own.txt"), "rows": 3},
        ],
        "universe_candidates": {"path": str(d / "candidates.parquet"), "column": "word",
                                "rows": len(candidates or UNIVERSE)},
    }
    if near:
        inputs["near_members"] = {"path": str(d / "near.parquet"), "column": "word", "rows": 4}
    return inputs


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
    assert table.column_names == ["word", "length", "lead"]
    assert table.column("word").to_pylist() == sort_words(WORDS)
    assert table.column("length").to_pylist() == [len(w) for w in sort_words(WORDS)]
    assert set(table.column("lead").to_pylist()) == {release.marker_value}
    meta = {k.decode(): v.decode() for k, v in table.schema.metadata.items()}
    assert not any(k.startswith("ceol.") for k in meta)
    assert meta["multiverse.statement"] == release.statement
    assert manifest["counts"]["strings"] == len(WORDS)
    notices = (out / "NOTICES.md").read_text(encoding="utf-8")
    assert notices.endswith(NOTICES) and release.statement in notices
    assert check_data(out, release, len(WORDS))


def test_same_bytes_twice(tmp_path, release):
    build(tmp_path, release, name="one")
    build(tmp_path, release, words=list(reversed(WORDS)), name="two")
    for name in ("words.txt", "words.txt.gz", "words.parquet", "SHA256SUMS", "NOTICES.md", "manifest.json"):
        assert (tmp_path / "one" / name).read_bytes() == (tmp_path / "two" / name).read_bytes(), name


def test_gather_merges_every_input(tmp_path):
    c = gather(write_inputs(tmp_path))
    assert sorted(c.words) == sorted(WORDS)
    assert c.in_universe == 8 and c.near_members_added == 2 and c.has_near_members
    assert c.parts == {"the CEOL Universe release": 4, "flagged": 2, "more": 2, "own": 3, "the near-members": 4}
    assert c.notices == NOTICES and c.labeled is None


def test_the_near_members_are_one_separable_input(tmp_path):
    with_near, without = gather(write_inputs(tmp_path)), gather(write_inputs(tmp_path, near=False))
    assert set(with_near.words) - set(without.words) == {"o'clock", "well-being"}
    assert without.near_members_added == 0 and not without.has_near_members


def test_the_universe_must_add_up_to_its_candidates(tmp_path):
    with pytest.raises(BuildError) as e:
        gather(write_inputs(tmp_path, candidates=UNIVERSE + ["extra"]))
    assert "extra" not in str(e.value)


def test_an_input_that_misses_its_row_count_fails(tmp_path):
    inputs = write_inputs(tmp_path)
    inputs["include"][2]["rows"] = 4
    with pytest.raises(BuildError):
        gather(inputs)


def test_which_input_a_string_came_from_changes_no_byte(tmp_path, release):
    """The same strings, split across inputs two ways, give the same files."""
    one = gather(write_inputs(tmp_path))
    build_files(one, tmp_path / "one", release)
    build_files(contents(reversed(sorted(one.words)), in_universe=one.in_universe, near=True), tmp_path / "two",
                release)
    for name in ("words.txt", "words.txt.gz", "words.parquet", "SHA256SUMS", "NOTICES.md", "manifest.json"):
        assert (tmp_path / "one" / name).read_bytes() == (tmp_path / "two" / name).read_bytes(), name


def test_the_contents_check(tmp_path, release):
    c = gather(write_inputs(tmp_path))
    build_files(c, tmp_path / "data", release)
    assert check_contents(tmp_path / "data", c.words, c.parts)
    with pytest.raises(BuildError):
        check_contents(tmp_path / "data", c.words + ["added"], c.parts)
    with pytest.raises(BuildError):
        check_contents(tmp_path / "data", c.words[1:], c.parts)


def test_the_check_catches_an_extra_column(tmp_path, release):
    build(tmp_path, release)
    out = tmp_path / "data"
    table = pq.read_table(out / "words.parquet")
    table = table.append_column("sources", table.column("word"))
    pq.write_table(table, out / "words.parquet")
    with pytest.raises(BuildError):
        check_data(out, release)


def test_the_check_catches_an_extra_file(tmp_path, release):
    build(tmp_path, release)
    (tmp_path / "data" / "some-of-the-words.txt").write_text("apple\n", encoding="utf-8")
    with pytest.raises(BuildError):
        check_data(tmp_path / "data", release)


def test_the_check_catches_a_lead_that_varies(tmp_path, release):
    build(tmp_path, release)
    out = tmp_path / "data"
    table = pq.read_table(out / "words.parquet")
    lead = [release.marker_value] * (table.num_rows - 1) + ["another"]
    table = table.set_column(2, "lead", pa.array(lead))
    pq.write_table(table, out / "words.parquet")
    with pytest.raises(BuildError):
        check_data(out, release)


def test_the_check_catches_a_changed_file(tmp_path, release):
    build(tmp_path, release)
    out = tmp_path / "data"
    (out / "words.txt").write_text("apple\nzebra\n", encoding="utf-8")
    with pytest.raises(BuildError):
        check_data(out, release)


@pytest.mark.parametrize("bad", ["", " apple", "apple ", "ice  cream", "tab\there", "line\nbreak",
                                 "cafe\u0301", "zero\u200bwidth", "no\u00a0break", "emoji\U0001f600",
                                 "dot\u00b7mid"])
def test_malformed_strings_fail(tmp_path, release, bad):
    assert string_problems([bad])
    with pytest.raises(BuildError):
        build(tmp_path, release, words=WORDS + [bad])


def test_duplicates_fail(tmp_path, release):
    with pytest.raises(BuildError):
        build(tmp_path, release, words=WORDS + ["apple"])


def test_no_marker(tmp_path, release):
    plain = dataclasses.replace(release, marker="none")
    build(tmp_path, plain)
    assert pq.read_table(tmp_path / "data" / "words.parquet").column_names == ["word", "length"]
    assert check_data(tmp_path / "data", plain)
    with pytest.raises(BuildError):
        check_data(tmp_path / "data", release)


def test_the_per_row_marker_is_ready_but_off(tmp_path, release):
    assert release.marker == "uniform"
    per_row = dataclasses.replace(release, marker="per_row")
    c = gather(write_inputs(tmp_path), per_row=True)
    assert c.labeled == {"zoo", "aardvark", "naïve", "œuvre", "ice cream", "apples"}
    build_files(c, tmp_path / "data", per_row)
    table = pq.read_table(tmp_path / "data" / "words.parquet")
    labels = dict(zip(table.column("word").to_pylist(), table.column("lead").to_pylist()))
    assert {w for w, v in labels.items() if v == release.per_row_value} == c.labeled
    assert {v for w, v in labels.items() if w not in c.labeled} == {None}
    assert check_data(tmp_path / "data", per_row)
    with pytest.raises(BuildError):
        check_data(tmp_path / "data", release)
    with pytest.raises(BuildError):
        build_site(tmp_path / "data", tmp_path / "site", per_row, {})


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
    manifest = build(tmp_path, release, in_universe=9, near=True)
    manifest["about_the_source"] = {"in_published_lists": 4}
    data = tmp_path / "data"
    (data / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    build_site(data, tmp_path / "site", release, manifest)
    build_hf(data, tmp_path / "hf", release, manifest)
    assert check_site(tmp_path / "site", data)
    assert check_hf(tmp_path / "hf", data)
    assert check_data(data, release)
    page = (tmp_path / "site" / "index.html").read_text(encoding="utf-8")
    assert "{{" not in page and "13" in page and "near-members" in page
    assert release.statement.replace("'", "’") in page
    card = (tmp_path / "hf" / "README.md").read_text(encoding="utf-8")
    assert card.startswith("---\nlicense: cc-by-sa-4.0\n") and "{{" not in card
    assert f"> {release.statement}" in card
    headers = (tmp_path / "site" / "_headers").read_text(encoding="utf-8")
    assert "'sha256-" in headers
    (tmp_path / "site" / "held.txt").write_text("x\n", encoding="utf-8")
    with pytest.raises(BuildError):
        check_site(tmp_path / "site", data)
