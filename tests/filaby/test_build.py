"""One source for the engine; generated files up to date; no student files; site basics."""
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

from conftest import ROOT, SITE

sys.path.insert(0, str(ROOT / "tools"))
import build_filaby  # noqa: E402

ENGINE = SITE / "engine"
PY = sorted(ENGINE.glob("*.py"))


def test_engine_zip_matches_source():
    """filaby/engine.zip is built from filaby/engine/ and holds nothing else."""
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / "engine.zip"
        build_filaby.build_engine_zip(fresh)
        # Windows requires both handles to close before TemporaryDirectory exits.
        with zipfile.ZipFile(fresh) as a, zipfile.ZipFile(SITE / "engine.zip") as b:
            assert sorted(a.namelist()) == sorted(b.namelist())
            assert [n for n in a.namelist() if a.read(n) != b.read(n)] == []


def test_engine_zip_has_schema_and_fonts():
    names = zipfile.ZipFile(SITE / "engine.zip").namelist()
    for n in ("engine-schema/result-rows.json", "engine-schema/report-layout.json", "engine-fonts/Regular.ttf",
              "pages_engine.py"):
        assert n in names


def test_generated_files_up_to_date():
    """report-data.js, checker-data.js and pdf/ equal a fresh build (python tools/build_filaby.py)."""
    with tempfile.TemporaryDirectory() as tmp:
        built = Path(tmp)
        build_filaby.build_engine_zip(built / "engine.zip")
        build_filaby.build_example(built)
        assert build_filaby.differences(built) == []


def test_engine_has_no_undefined_names():
    """pyflakes finds names used but never defined or imported (the missing `import re`)."""
    pyflakes = pytest.importorskip("pyflakes.api")
    from pyflakes import reporter
    import io
    out = io.StringIO()
    pyflakes.checkPath  # noqa: B018
    problems = []
    for path in PY:
        out.seek(0); out.truncate()
        pyflakes.checkPath(str(path), reporter.Reporter(out, out))
        problems += [l for l in out.getvalue().splitlines() if "undefined name" in l]
    assert problems == []


@pytest.mark.parametrize("path", PY, ids=[p.name for p in PY])
def test_lf_line_endings(path):
    assert b"\r\n" not in path.read_bytes()


def test_no_company_names_in_engine():
    """Text comes from the workbook through general rules, never from branches on a company's name."""
    names = ["Example S.A.", "Ejemplo", "Logística", "Logistica", "Envases"]
    hits = [f"{p.name}:{i}: {line.strip()}" for p in PY
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
            if any(n in line for n in names) and not line.strip().startswith("#")]
    assert hits == []


STUDENT = re.compile(r"porsche|zeiss|czm|schott|orange|d[eę]bica|pcc|rokita|committee|team_files|matrikel",
                     re.IGNORECASE)
ALLOWED_XLSX = {SITE / "workbooks", ROOT / "tests" / "filaby" / "fixtures"}


def test_no_student_workbooks_in_repository():
    """Only the invented Spain workbooks and the test fixtures; nothing from teams or committees."""
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    files = [ROOT / f for f in tracked] if tracked else [p for p in ROOT.rglob("*") if ".git" not in p.parts]
    bad = [str(p.relative_to(ROOT)) for p in files
           if p.suffix.lower() in (".xlsx", ".xlsm", ".xls") and p.parent not in ALLOWED_XLSX]
    bad += [str(p.relative_to(ROOT)) for p in files if STUDENT.search(p.name)]
    assert bad == []


def test_site_title_is_filaby():
    for name in ("index.html", "app.js"):
        assert "Fiscal Labyrinths" not in (SITE / name).read_text(encoding="utf-8")
