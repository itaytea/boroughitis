"""Tests for scripts/audit_data.py on a small fixture dataset."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import audit_data  # noqa: E402

BIG = "M10,10 " + " ".join(f"L{10 + i},{10 + i}" for i in range(1, 60, 4)) + " L90,10 Z"
SMALL = "M10,10 L15,10 L15,15 Z"


def svg(d):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path d="{d}"/></svg>'


@pytest.fixture
def data_dir(tmp_path):
    munis = [
        {"id": "a", "population": 500, "borders": ["b"]},
        {"id": "b", "population": 30000, "borders": ["a", "c"]},
        {"id": "c", "population": 2000, "borders": ["b"]},
        {"id": "lonely", "population": 100, "borders": []},
    ]
    (tmp_path / "municipalities.json").write_text(json.dumps(munis))
    (tmp_path / "schedule.json").write_text(
        json.dumps({"start_date": "2026-01-01", "munis": ["a", "b", "c", "lonely"]}))
    out = tmp_path / "outlines"
    out.mkdir()
    for m in munis:
        (out / f"{m['id']}.svg").write_text(svg(SMALL if m["id"] == "c" else BIG))
    return tmp_path


def test_reports_findings(data_dir):
    res, errors = audit_data.audit(data_dir)
    assert errors == []
    assert res["isolated"] == ["lonely"]
    assert [i for i, _ in res["tiny"]] == ["c"]
    assert res["pop_hist"]["< 1,000"] == 2
    assert res["pop_hist"]["20,000 - 49,999"] == 1
    assert res["nb_hist"][0] == 1 and res["nb_hist"][2] == 1


def test_main_stdout_exit_zero(data_dir, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert audit_data.main(["--data-dir", str(data_dir)]) == 0
    assert "Isolated municipalities (no neighbors): 1" in capsys.readouterr().out


def test_main_writes_step_summary(data_dir, tmp_path, monkeypatch, capsys):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert audit_data.main(["--data-dir", str(data_dir)]) == 0
    assert "# Data audit" in summary.read_text()
    assert capsys.readouterr().out == ""


def test_unknown_scheduled_id_is_hard_error(data_dir, capsys):
    (data_dir / "schedule.json").write_text(json.dumps({"munis": ["a", "zzz"]}))
    assert audit_data.main(["--data-dir", str(data_dir)]) == 1
    assert "zzz" in capsys.readouterr().err


def test_missing_file_is_hard_error(data_dir):
    (data_dir / "schedule.json").unlink()
    assert audit_data.main(["--data-dir", str(data_dir)]) == 1


def test_missing_outline_is_hard_error(data_dir):
    (data_dir / "outlines" / "a.svg").unlink()
    assert audit_data.main(["--data-dir", str(data_dir)]) == 1
