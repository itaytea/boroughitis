"""Tests for the atomic output helpers (stdlib only; no network or geopandas)."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from atomic_io import swap_directory, write_text_atomic  # noqa: E402


def test_write_text_atomic_creates_and_overwrites(tmp_path):
    p = tmp_path / "out.json"
    write_text_atomic(p, "one")
    assert p.read_text(encoding="utf-8") == "one"
    write_text_atomic(p, "two")
    assert p.read_text(encoding="utf-8") == "two"
    assert [f.name for f in tmp_path.iterdir()] == ["out.json"]


def test_write_text_atomic_utf8(tmp_path):
    p = tmp_path / "u.txt"
    write_text_atomic(p, "Pené – café")
    assert p.read_bytes() == "Pené – café".encode("utf-8")


def test_write_text_atomic_failure_keeps_old_and_cleans_tmp(tmp_path, monkeypatch):
    p = tmp_path / "out.json"
    p.write_text("keep", encoding="utf-8")

    def boom(*a, **k):
        raise OSError("boom")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        write_text_atomic(p, "new")
    assert p.read_text(encoding="utf-8") == "keep"
    assert [f.name for f in tmp_path.iterdir()] == ["out.json"]


def test_swap_directory_removes_stale_files(tmp_path):
    target = tmp_path / "outlines"
    target.mkdir()
    (target / "stale.svg").write_text("x")
    (target / "keep.svg").write_text("old")
    new = tmp_path / ".outlines.tmp"
    new.mkdir()
    (new / "keep.svg").write_text("new")
    swap_directory(new, target)
    assert sorted(f.name for f in target.iterdir()) == ["keep.svg"]
    assert (target / "keep.svg").read_text() == "new"
    assert not new.exists()
    assert not (tmp_path / "outlines.old").exists()


def test_swap_directory_without_existing_target(tmp_path):
    new = tmp_path / ".outlines.tmp"
    new.mkdir()
    (new / "a.svg").write_text("a")
    swap_directory(new, tmp_path / "outlines")
    assert (tmp_path / "outlines" / "a.svg").read_text() == "a"


def test_swap_directory_restores_old_on_failure(tmp_path):
    target = tmp_path / "outlines"
    target.mkdir()
    (target / "a.svg").write_text("old")
    with pytest.raises(OSError):
        swap_directory(tmp_path / "missing", target)
    assert (target / "a.svg").read_text() == "old"
