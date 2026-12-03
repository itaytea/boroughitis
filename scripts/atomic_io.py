"""Small filesystem helpers for build_data.py (stdlib only, easy to test)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def write_text_atomic(path: Path, text: str) -> None:
    """Write UTF-8 text to path via a temp file in the same dir + os.replace."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def swap_directory(new_dir: Path, target: Path) -> None:
    """Replace target with new_dir: rename old aside, rename new in, delete old."""
    new_dir, target = Path(new_dir), Path(target)
    old = target.with_name(target.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    had_old = target.exists()
    if had_old:
        os.rename(target, old)
    try:
        os.rename(new_dir, target)
    except BaseException:
        if had_old:
            os.rename(old, target)
        raise
    if had_old:
        shutil.rmtree(old)
