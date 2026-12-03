"""The site build ships only the allowlisted files. Stdlib + pytest."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402


@pytest.fixture(scope="module")
def dist(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "dist"
    build_site.build(out)
    return out


def test_required_files_present(dist):
    for name in build_site.REQUIRED:
        assert (dist / name).is_file(), name
    assert list((dist / "data").glob("*.json"))
    assert list((dist / "data" / "outlines").glob("*.svg"))


def test_nothing_unwanted_shipped(dist):
    files = [p for p in dist.rglob("*") if p.is_file()]
    for p in files:
        parts = p.relative_to(dist).parts
        assert parts[0] not in ("scripts", "tests", ".github"), p
        assert p.suffix not in (".md", ".py"), p


def test_index_local_refs_exist(dist):
    html = (dist / "index.html").read_text()
    refs = re.findall(r'(?:src|href)="([^"]+)"', html)
    local = [r for r in refs if not re.match(r"(?:[a-z][a-z0-9+.-]*:|//|#)", r, re.I)]
    assert local
    for ref in local:
        path = ref.split("#")[0].split("?")[0].lstrip("/")
        assert (dist / path).is_file(), ref


def test_missing_required_file_fails(tmp_path):
    out = tmp_path / "dist"
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(FileNotFoundError):
        build_site.build(out, root=empty)
