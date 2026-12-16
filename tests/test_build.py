"""The build on small lists: order, file formats, inputs, columns, the marker, and same bytes twice."""

from __future__ import annotations

import dataclasses
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from multiverse.__main__ import about_the_source, check_readme, main
from multiverse.check import check_contents, check_data, check_hf, check_site, check_source
from multiverse.common import DATA_FILES, ROOT, BuildError, load_release, sha256_file, shape_counts, string_problems
from multiverse.data import Contents, build_files, check_notices, gather, sort_words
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
    pq.write_table(pa.table({"word": ["apple", "zebra", "a", "éclair"], "panel_count": [2, 0, None, 1]}),
                   d / "release.parquet")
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
    inputs["universe"]["notices_sha256"] = sha256_file(d / "NOTICES.md")
    for key in ("universe", "universe_candidates", "near_members"):
        if key in inputs:
            inputs[key]["sha256"] = sha256_file(Path(inputs[key]["path"]))
    for item in inputs["include"]:
        item["sha256"] = sha256_file(Path(item["path"]))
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
    with pytest.raises(BuildError, match="own: 3 rows, expected 4"):
        gather(inputs)


@pytest.mark.parametrize("key", ["sha256", "rows"])
@pytest.mark.parametrize("section, label", [("universe", "CEOL Universe release"), ("include", "own"),
                                            ("universe_candidates", "candidates"), ("near_members", "near-members")])
def test_required_input_pins(tmp_path, section, label, key):
    inputs = write_inputs(tmp_path)
    item = inputs[section] if section != "include" else inputs[section][2]
    del item[key]
    with pytest.raises(BuildError, match=f"{label}: .*{key}"):
        gather(inputs)


def test_required_candidates_and_notices_hash(tmp_path):
    inputs = write_inputs(tmp_path)
    with pytest.raises(BuildError, match="universe_candidates"):
        gather({k: v for k, v in inputs.items() if k != "universe_candidates"})
    del inputs["universe"]["notices_sha256"]
    with pytest.raises(BuildError, match="notices: missing sha256"):
        gather(inputs)
    inputs["universe"]["notices_sha256"] = "0" * 64
    with pytest.raises(BuildError, match="notices: .*pinned sha256"):
        gather(inputs)


@pytest.mark.parametrize("bad", ["", "  ", "a\vb", "a\tb", "a\rb", "a\x00b", "a\x85b", "a\u2028b"])
def test_bad_text_record_names_input_and_line(tmp_path, bad):
    inputs = write_inputs(tmp_path)
    item = inputs["include"][2]
    path = Path(item["path"])
    path.write_bytes(f"first\r\n{bad}\nlast\n".encode())
    item["sha256"] = sha256_file(path)
    with pytest.raises(BuildError, match="own: line 2 "):
        gather(inputs)


def test_text_accepts_crlf_but_not_a_final_bare_cr(tmp_path):
    inputs = write_inputs(tmp_path)
    item = inputs["include"][2]
    path = Path(item["path"])
    path.write_bytes(b"'tis\r\nice cream\r\napples")
    item["sha256"] = sha256_file(path)
    assert sorted(gather(inputs).words) == sorted(WORDS)
    path.write_bytes(path.read_bytes() + b"\r")
    item["sha256"] = sha256_file(path)
    with pytest.raises(BuildError, match="own: line 3 "):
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
    with pytest.raises(BuildError, match="words.parquet: columns .*sources"):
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
    with pytest.raises(BuildError, match="lead column has 2 values"):
        check_data(out, release)


def test_null_length_fails(tmp_path, release):
    build(tmp_path, release)
    out = tmp_path / "data"
    table = pq.read_table(out / "words.parquet")
    lengths = table.column("length").to_pylist()
    lengths[0] = None
    table = table.set_column(1, "length", pa.array(lengths, type=pa.int16()))
    pq.write_table(table, out / "words.parquet")
    with pytest.raises(BuildError, match="length column"):
        check_data(out, release)


@pytest.mark.parametrize("change", ["field", "metadata", "type"])
def test_parquet_schema_and_metadata(tmp_path, release, change):
    build(tmp_path, release)
    out = tmp_path / "data"
    table = pq.read_table(out / "words.parquet")
    if change == "field":
        field = table.schema.field(0).with_metadata({"extra": "value"})
        table = table.set_column(0, field, table.column(0))
    elif change == "metadata":
        table = table.replace_schema_metadata({**table.schema.metadata, b"multiverse.version": b"other"})
    else:
        table = table.set_column(1, "length", table.column("length").cast("int32"))
    pq.write_table(table, out / "words.parquet")
    with pytest.raises(BuildError, match="schema or metadata"):
        check_data(out, release)


def test_final_row_group_has_a_limit(tmp_path, release, monkeypatch):
    build(tmp_path, release)
    monkeypatch.setattr("multiverse.check.ROW_GROUP", len(WORDS) - 1)
    with pytest.raises(BuildError, match="row groups"):
        check_data(tmp_path / "data", release)


@pytest.mark.parametrize("section, key, value", [
    ("counts", "longest", 9), ("counts", "with_a_space", 2), ("counts", "extra", 0),
    ("words.txt", "bytes", 1), ("words.txt.gz", "sha256", "0" * 64), ("words.parquet", "extra", 1),
    ("contents", "more", 99), ("contents", "extra", 1), ("contents", "near_members", 0),
    ("about_the_source", "in_published_lists", 14), ("about_the_source", "extra", 0),
])
def test_manifest_matches_the_files(tmp_path, release, section, key, value):
    manifest = build(tmp_path, release)
    manifest["about_the_source"] = {"in_published_lists": 2}
    record = manifest["files"][section] if section in DATA_FILES else manifest[section]
    record[key] = value
    (tmp_path / "data" / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(BuildError, match="manifest.json"):
        check_data(tmp_path / "data", release)


@pytest.mark.parametrize("change", ["split", "near", "listed", "missing"])
def test_manifest_source_aggregates_match_inputs(tmp_path, release, change):
    inputs = write_inputs(tmp_path)
    c = gather(inputs)
    out = tmp_path / "data"
    manifest = build_files(c, out, release)
    about = about_the_source(inputs)
    assert about == {"in_published_lists": 2}
    manifest["about_the_source"] = about.copy()
    path = out / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    check_source(out, c, about)
    if change == "split":
        manifest["contents"]["in_the_ceol_universe"] += 1
        manifest["contents"]["more"] -= 1
    elif change == "near":
        manifest["contents"]["near_members"] = False
    elif change == "listed":
        manifest["about_the_source"]["in_published_lists"] += 1
    else:
        del manifest["about_the_source"]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(BuildError, match="source aggregates"):
        check_source(out, c, about)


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
    commands = f"curl -fL -o words.txt.gz '{release.hf_file_url('words.txt.gz')}'\ngunzip words.txt.gz\nwc -l words.txt"
    assert f"```sh\n{commands}\n```\n\n`wc -l` prints 13." in card
    assert f"<pre><code>{commands}</code></pre>" in page and "<code>wc -l</code> prints 13." in page
    for text in (card, page):
        assert "A random sample of them is mostly scanning errors" in text
        assert "the eight published word lists the CEOL Universe counts" in text
        assert "Share a changed version under CC BY-SA 4.0 or a license compatible with it." in text
    assert f"version {release.source_version}, other strings, and the near-members |" in card
    for label, count in [("Every string", 13), ("From the CEOL Universe", 9), ("Near-members and others", 4),
                         ("Letters a to z only", 6), ("With a space", 1), ("With an apostrophe", 2),
                         ("With a hyphen", 1), ("With an accent or a ligature", 3)]:
        assert f"| {label} | {count} |" in card
    assert "Lengths run from 1 to 10 characters." in card
    headers = (tmp_path / "site" / "_headers").read_text(encoding="utf-8")
    assert "'sha256-" in headers
    (tmp_path / "site" / "held.txt").write_text("x\n", encoding="utf-8")
    with pytest.raises(BuildError):
        check_site(tmp_path / "site", data)


@pytest.fixture
def display_manifest(tmp_path, release):
    """Distinct values after rounding make swapped labels visible."""
    manifest = build(tmp_path, release, in_universe=9, near=True)
    manifest["about_the_source"] = {"in_published_lists": 2}
    for name, size in zip(DATA_FILES, [3_000_000, 1_000_000, 2_000_000]):
        manifest["files"][name]["bytes"] = size
    return manifest


def test_card_sizes_and_rounded_count(tmp_path, release, display_manifest):
    display_manifest["about_the_source"]["in_published_lists"] = 1_234_567
    build_hf(tmp_path / "data", tmp_path / "hf", release, display_manifest)
    card = (tmp_path / "hf" / "README.md").read_text(encoding="utf-8")
    assert "About 1.2 million of the strings" in card
    for name, size in zip(DATA_FILES, ["3.0 MB", "1.0 MB", "2.0 MB"]):
        row = next(line for line in card.splitlines() if line.startswith(f"| `{name}` |"))
        assert row.endswith(f"| {size} |")


@pytest.mark.parametrize("name", ["README.md", "LICENSE"])
def test_dataset_folder_rejects_drift(tmp_path, release, name):
    manifest = build(tmp_path, release)
    data, hf = tmp_path / "data", tmp_path / "hf"
    build_hf(data, hf, release, manifest)
    path = hf / name
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    with pytest.raises(BuildError, match=f"dataset folder: {name}"):
        check_hf(hf, data, release)


@pytest.mark.parametrize("change", ["sizes", "13 of them", "all 9", "its 9 candidates", "4 more", "0.0 million"])
def test_readme_numbers_belong_to_their_claims(tmp_path, release, display_manifest, monkeypatch, change):
    monkeypatch.setattr("multiverse.__main__.ROOT", tmp_path)
    data = tmp_path / "data"
    (data / "manifest.json").write_text(json.dumps(display_manifest), encoding="utf-8")
    readme = f"""English words and word-like strings: 13 of them in version {release.version} (today).
{release.statement}
The CEOL Universe, version {release.source_version}: all 9, including the ones its own release leaves out.
It adds 4 more. The inputs add up to exactly its 9 candidates.
About 0.0 million of the strings are in at least one of the eight published word lists the CEOL Universe counts.
| `words.txt` | Text; 3.0 MB |
| `words.txt.gz` | Gzip; 1.0 MB |
| `words.parquet` | Parquet; 2.0 MB |
"""
    path = tmp_path / "README.md"
    path.write_text(readme, encoding="utf-8")
    assert check_readme(data)
    if change == "sizes":
        readme = readme.replace("Gzip; 1.0", "Gzip; 2.0").replace("Parquet; 2.0", "Parquet; 1.0")
    else:
        readme = readme.replace(change, "999") + change
    path.write_text(readme, encoding="utf-8")
    with pytest.raises(BuildError, match="README.md"):
        check_readme(data)


def test_reproduce_compares_each_data_file(tmp_path):
    inputs = write_inputs(tmp_path)
    universe = inputs["universe"]
    candidates = {k: universe[k] for k in ("path", "rows", "sha256")}
    config = tmp_path / "synthetic.toml"
    with config.open("w", encoding="utf-8") as f:
        for section, values in [("universe", universe), ("universe_candidates", candidates)]:
            print(f"[{section}]", file=f)
            for key, value in values.items():
                print(f"{key} = {json.dumps(value)}", file=f)
    assert main(["data", "--inputs", str(config), "--out", str(tmp_path / "dist")]) == 0
    cmd = ["make", "-f", ROOT / "Makefile", "reproduce", "OUT=dist", "INPUTS=synthetic.toml",
           f'PY="{sys.executable}"']
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT), os.getenv("PYTHONPATH", "")])}
    subprocess.run(cmd, cwd=tmp_path, env=env, check=True)
    for name in DATA_FILES:
        path = tmp_path / "dist" / "data" / name
        original = path.read_bytes()
        path.write_bytes(original + b"x")
        run = subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True, text=True)
        assert run.returncode != 0 and name in run.stdout + run.stderr
        path.write_bytes(original)


def test_only_make_notices_updates_the_repository(tmp_path, release, monkeypatch):
    monkeypatch.setattr("multiverse.data.ROOT", tmp_path)
    build(tmp_path, release, name="dist/data")
    data = tmp_path / "dist" / "data"
    kept = tmp_path / "NOTICES.md"
    kept.write_bytes(b"Previous version\n")
    with pytest.raises(BuildError, match="make notices"):
        check_notices(data)
    assert kept.read_bytes() == b"Previous version\n"
    subprocess.run(["make", "-f", ROOT / "Makefile", "notices", "OUT=dist"], cwd=tmp_path, check=True)
    assert kept.read_bytes() == (data / "NOTICES.md").read_bytes()
    check_notices(data)
