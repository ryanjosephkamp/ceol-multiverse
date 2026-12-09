"""python3 -m multiverse <step> [--inputs inputs.toml] [--out dist]

Steps:
  data    read the pinned CEOL Universe release and write the list's files to dist/data
  site    build the one-page site into dist/site
  hf      build the Hugging Face dataset folder into dist/hf
  check   read the built files back and check them, the exclusions included
  scan    check the published text against the local terms file
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

from multiverse.check import check_data, check_hf, check_site
from multiverse.common import ROOT, BuildError, load_exclusions, load_inputs, load_release
from multiverse.data import build_files, read_universe, sync_notices
from multiverse.hf import build_hf
from multiverse.scan import scan
from multiverse.site import build_site


def about_the_source(inputs: dict) -> dict:
    """Two aggregate counts from the CEOL Universe's public fields, for one sentence on the site."""
    t = pq.read_table(inputs["universe"]["path"], columns=["panel_count", "gb_type"])
    listed = pc.greater(pc.fill_null(t["panel_count"], 0), 0)
    books = pc.and_(pc.invert(listed), pc.fill_null(t["gb_type"], False))
    return {"in_published_lists": pc.sum(listed).as_py(),
            "in_google_books_and_no_published_list": pc.sum(books).as_py()}


def check_readme(data_dir: Path) -> list[str]:
    """The README's numbers are the build's."""
    from multiverse.site import megabytes
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    numbers = [f"{manifest['counts']['strings']:,}", f"{manifest['about_the_source']['in_published_lists']:,}"]
    numbers += [megabytes(f["bytes"]) for f in manifest["files"].values()]
    missing = [n for n in numbers if n not in readme]
    if missing:
        raise BuildError(f"README.md lacks the build's numbers: {missing}")
    return ["README.md: its count and file sizes are the build's"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="multiverse")
    ap.add_argument("step", choices=["data", "site", "hf", "check", "scan"])
    ap.add_argument("--inputs", type=Path, default=ROOT / "inputs.toml")
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    args = ap.parse_args(argv)
    release = load_release()
    data_dir = args.out / "data"
    try:
        if args.step == "data":
            inputs = load_inputs(args.inputs)
            words, notices = read_universe(inputs)
            manifest = build_files(words, data_dir, release, load_exclusions(inputs), notices)
            manifest["about_the_source"] = about_the_source(inputs)
            (data_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            if args.out.resolve() == (ROOT / "dist").resolve():
                sync_notices(data_dir)
            print(f"data: {manifest['counts']['strings']:,} strings written to {data_dir}")
        elif args.step in ("site", "hf"):
            manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
            if args.step == "site":
                build_site(data_dir, args.out / "site", release, manifest)
            else:
                build_hf(data_dir, args.out / "hf", release, manifest)
            print(f"{args.step}: built {args.out / args.step}")
        elif args.step == "check":
            inputs = load_inputs(args.inputs)
            done = check_data(data_dir, release, load_exclusions(inputs), inputs["universe"].get("rows"))
            done += check_site(args.out / "site", data_dir)
            done += check_hf(args.out / "hf", data_dir)
            if (ROOT / "NOTICES.md").read_bytes() != (data_dir / "NOTICES.md").read_bytes():
                raise BuildError("the repository's NOTICES.md differs from the build's")
            done.append("NOTICES.md: the repository's copy matches the build's")
            done += check_readme(data_dir)
            print("\n".join(f"ok  {line}" for line in done))
        elif args.step == "scan":
            inputs = load_inputs(args.inputs)
            print("\n".join(f"ok  {line}" for line in scan(Path(inputs["scan"]["terms"]), args.out)))
    except BuildError as e:
        print(f"FAILED ({args.step}): {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
