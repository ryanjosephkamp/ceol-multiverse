"""python3 -m multiverse <step> [--inputs inputs.toml] [--out dist]

Steps:
  data    read the pinned inputs, merge them, and write the list's files to dist/data
  site    build the one-page site into dist/site
  hf      build the Hugging Face dataset folder into dist/hf
  check   read the built files back and check them, against the inputs too
  scan    check the published text against the local terms file
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

from multiverse.check import check_contents, check_data, check_hf, check_site
from multiverse.common import ROOT, BuildError, load_inputs, load_release
from multiverse.data import build_files, gather, sync_notices
from multiverse.hf import build_hf
from multiverse.scan import scan
from multiverse.site import build_site


def about_the_source(inputs: dict) -> dict:
    """One aggregate count from the CEOL Universe release's public fields, for one rounded sentence
    on the site: its strings in at least one published list."""
    t = pq.read_table(inputs["universe"]["path"], columns=["panel_count"])
    return {"in_published_lists": pc.sum(pc.greater(pc.fill_null(t["panel_count"], 0), 0)).as_py()}


def check_readme(data_dir: Path) -> list[str]:
    """The README's numbers and statement are the build's."""
    from multiverse.site import megabytes, millions
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    contents = manifest["contents"]
    numbers = [f"{manifest['counts']['strings']:,}", f"{contents['in_the_ceol_universe']:,}",
               f"{contents['more']:,}", millions(manifest["about_the_source"]["in_published_lists"])]
    numbers += [megabytes(f["bytes"]) for f in manifest["files"].values()]
    missing = [n for n in numbers if n not in readme]
    if missing:
        raise BuildError(f"README.md lacks the build's numbers: {missing}")
    if " ".join(load_release().statement.split()) not in readme:
        raise BuildError("README.md lacks multiverse.toml's statement")
    return ["README.md: its counts, file sizes, and statement are the build's"]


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
            contents = gather(inputs, per_row=release.marker == "per_row")
            if data_dir.exists():
                for p in data_dir.iterdir():
                    p.unlink()
            manifest = build_files(contents, data_dir, release)
            manifest["about_the_source"] = about_the_source(inputs)
            (data_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            if args.out.resolve() == (ROOT / "dist").resolve():
                sync_notices(data_dir)
            print(f"data: {manifest['counts']['strings']:,} strings written to {data_dir}: "
                  + ", ".join(f"{n:,} ({name})" for name, n in contents.parts.items())
                  + f"; the near-members added {contents.near_members_added:,}")
        elif args.step in ("site", "hf"):
            manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
            if args.step == "site":
                build_site(data_dir, args.out / "site", release, manifest)
            else:
                build_hf(data_dir, args.out / "hf", release, manifest)
            print(f"{args.step}: built {args.out / args.step}")
        elif args.step == "check":
            inputs = load_inputs(args.inputs)
            done = check_data(data_dir, release)
            contents = gather(inputs)
            done += check_contents(data_dir, contents.words, contents.parts)
            del contents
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
