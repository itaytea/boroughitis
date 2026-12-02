"""Audit the generated data for puzzle fairness and data quality.

Reports municipalities with no bordering neighbors, outlines with a tiny
bounding box or very few points, and histograms of scheduled answers by
population and neighbor count.

Markdown goes to $GITHUB_STEP_SUMMARY when set, otherwise stdout.
Exit status is non-zero only on hard errors (missing files, a scheduled id
that is not in municipalities.json).

Usage: python3 scripts/audit_data.py [--data-dir DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

DEFAULT_DATA = Path(__file__).resolve().parent.parent / "data"

MIN_EXTENT = 20.0  # outline bbox side (viewBox units, 0-100) below this is "tiny"
MIN_POINTS = 12    # fewer path points than this is "few points"

POP_BUCKETS = [
    (0, 1000, "< 1,000"),
    (1000, 5000, "1,000 - 4,999"),
    (5000, 20000, "5,000 - 19,999"),
    (20000, 50000, "20,000 - 49,999"),
    (50000, float("inf"), ">= 50,000"),
]
NUM_RE = re.compile(r"(-?\d+(?:\.\d+)?)[ ,](-?\d+(?:\.\d+)?)")


class AuditError(Exception):
    pass


def load_json(path: Path):
    if not path.is_file():
        raise AuditError(f"missing file: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise AuditError(f"invalid JSON in {path}: {e}")


def outline_stats(path: Path) -> tuple[float, float, int]:
    """Return (width, height, point count) of the outline's coordinates."""
    text = path.read_text(encoding="utf-8")
    pts = [(float(a), float(b)) for a, b in NUM_RE.findall(
        " ".join(re.findall(r'\bd="([^"]*)"', text)))]
    if not pts:
        return 0.0, 0.0, 0
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return max(xs) - min(xs), max(ys) - min(ys), len(pts)


def audit(data_dir: Path) -> tuple[dict, list[str]]:
    """Return (results, hard_errors)."""
    errors: list[str] = []
    munis = load_json(data_dir / "municipalities.json")
    schedule = load_json(data_dir / "schedule.json")
    by_id = {m["id"]: m for m in munis}

    isolated = sorted(m["id"] for m in munis if not m.get("borders"))

    tiny = []
    outlines_dir = data_dir / "outlines"
    if not outlines_dir.is_dir():
        errors.append(f"missing directory: {outlines_dir}")
    else:
        for m in munis:
            f = outlines_dir / f"{m['id']}.svg"
            if not f.is_file():
                errors.append(f"missing outline: {f}")
                continue
            w, h, n = outline_stats(f)
            reasons = []
            if max(w, h) < MIN_EXTENT:
                reasons.append(f"bbox {w:.1f}x{h:.1f}")
            if n < MIN_POINTS:
                reasons.append(f"{n} points")
            if reasons:
                tiny.append((m["id"], ", ".join(reasons)))

    ids = schedule.get("munis", []) if isinstance(schedule, dict) else []
    missing = [i for i in ids if i not in by_id]
    for i in missing:
        errors.append(f"scheduled id not found: {i}")
    scheduled = [by_id[i] for i in ids if i in by_id]

    pop_hist = Counter()
    for m in scheduled:
        for lo, hi, label in POP_BUCKETS:
            if lo <= m.get("population", 0) < hi:
                pop_hist[label] += 1
                break
    nb_hist = Counter(min(len(m.get("borders", [])), 10) for m in scheduled)

    return {
        "total": len(munis),
        "scheduled": len(ids),
        "isolated": isolated,
        "tiny": tiny,
        "pop_hist": pop_hist,
        "nb_hist": nb_hist,
    }, errors


def bar(n: int, total: int) -> str:
    return "#" * round(30 * n / total) if total else ""


def render(res: dict, errors: list[str]) -> str:
    out = ["# Data audit", ""]
    out.append(f"- Municipalities: {res['total']}")
    out.append(f"- Scheduled answers: {res['scheduled']}")
    out.append(f"- Isolated municipalities (no neighbors): {len(res['isolated'])}")
    out.append(f"- Tiny/sparse outlines: {len(res['tiny'])}")
    out.append(f"- Hard errors: {len(errors)}")
    out.append("")
    if errors:
        out += ["## Errors", ""] + [f"- {e}" for e in errors[:50]] + [""]
    out += ["## Municipalities with no bordering neighbors", ""]
    out += [f"- {i}" for i in res["isolated"]] or ["None."]
    out += ["", f"## Tiny outlines (bbox < {MIN_EXTENT:g} or < {MIN_POINTS} points)", ""]
    out += [f"- {i}: {why}" for i, why in res["tiny"]] or ["None."]
    n = res["scheduled"]
    out += ["", "## Scheduled answers by population", "", "| Population | Count | |", "|---|---|---|"]
    for _, _, label in POP_BUCKETS:
        c = res["pop_hist"].get(label, 0)
        out.append(f"| {label} | {c} | `{bar(c, n)}` |")
    out += ["", "## Scheduled answers by neighbor count", "", "| Neighbors | Count | |", "|---|---|---|"]
    for k in sorted(res["nb_hist"]):
        label = f"{k}+" if k == 10 else str(k)
        c = res["nb_hist"][k]
        out.append(f"| {label} | {c} | `{bar(c, n)}` |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    args = ap.parse_args(argv)
    try:
        res, errors = audit(args.data_dir)
    except AuditError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    md = render(res, errors)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(md)
    else:
        sys.stdout.write(md)
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
