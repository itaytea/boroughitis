#!/usr/bin/env python3
"""Assemble the deployable site into an output directory (default dist/).

Only an explicit allowlist is copied, so scripts/, tests/, .github/ and
docs never get published. Stdlib only.

    python3 scripts/build_site.py [--out dist]
"""
import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED = ["index.html", "styles.css", "game.js", "_headers"]
OPTIONAL = ["favicon.svg"]
GLOBS = ["data/*.json", "data/outlines/*.svg"]


def collect(root):
    """Return (files, missing) as lists of paths relative to root."""
    missing = [name for name in REQUIRED if not (root / name).is_file()]
    files = [name for name in REQUIRED if (root / name).is_file()]
    files += [name for name in OPTIONAL if (root / name).is_file()]
    for pattern in GLOBS:
        files += sorted(p.relative_to(root).as_posix() for p in root.glob(pattern) if p.is_file())
    return files, missing


def build(out, root=ROOT):
    """Build the site into out. Returns (file_count, total_bytes)."""
    files, missing = collect(root)
    if missing:
        raise FileNotFoundError("missing required file(s): " + ", ".join(missing))
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    total = 0
    for rel in files:
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, dest)
        total += dest.stat().st_size
    return len(files), total


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="dist", help="output directory (default: dist/)")
    args = ap.parse_args(argv)
    try:
        count, total = build(args.out)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"{count} files, {total} bytes -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
