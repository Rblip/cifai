"""Shared fixtures for the FiLaby regression tests.

The engine under test is chosen with FILABY_ENGINE:
    source (default)  filaby/engine/
    zip               filaby/engine.zip, unpacked into a temporary folder (what the browser runs)

Tests listed in TODO.txt (or marked @pytest.mark.todo) describe agreed behaviour that is not implemented yet. They are
expected to fail (strict xfail). When a change makes one pass, pytest reports it as a failure
("XPASS(strict)"): remove its line from TODO.txt in the same commit, so the test guards the fix from then on.

Optional, local only: FILABY_TEAM_DIR points at a folder with "Company workbooks/" and
"Committee workbooks/" (real team files). Never commit such files or their output.
"""
import json
import os
import re
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "filaby"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
EXPECTED = json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))


def pytest_configure(config):
    config.addinivalue_line("markers", "todo: agreed behaviour, not yet implemented (strict xfail)")


TODO_FILE = Path(__file__).resolve().parent / "TODO.txt"


def _todo_ids():
    lines = TODO_FILE.read_text(encoding="utf-8").splitlines() if TODO_FILE.exists() else []
    return {l.split("#")[0].strip() for l in lines if l.split("#")[0].strip()}


def pytest_collection_modifyitems(config, items):
    todo = _todo_ids()
    for item in items:
        file, _, name = item.nodeid.partition("::")
        test_id = Path(file).name + "::" + name
        if test_id in todo or item.get_closest_marker("todo"):
            item.add_marker(pytest.mark.xfail(strict=True, reason="todo: not implemented yet"))


def _engine_dir():
    choice = os.environ.get("FILABY_ENGINE", "source")
    if choice == "source":
        return SITE / "engine"
    if choice == "zip":
        tmp = Path(tempfile.mkdtemp(prefix="filaby-engine-"))
        with zipfile.ZipFile(SITE / "engine.zip") as z:
            z.extractall(tmp)
        return tmp
    raise ValueError(f"FILABY_ENGINE must be 'source' or 'zip', not {choice!r}")


ENGINE_DIR = _engine_dir()
sys.path.insert(0, str(ENGINE_DIR))


# ---------------------------------------------------------------- running the engine

class Run:
    """The engine's output for one set of workbooks: companies (with results) and documents."""

    def __init__(self, paths, committees=()):
        from pages_engine import prepare_reports
        from web_reports import build_bundle
        coverage = dict(included=[], omitted=[], notes=[])
        documents, companies, countries, committee_data, checks = prepare_reports(
            [Path(p) for p in paths], [Path(p) for p in committees], coverage)
        self.companies = {c["name"]: c for c in companies}
        self.countries = countries
        self.bundle = build_bundle(documents, companies, countries, checks, coverage, False, committee_data)
        self.docs = {d["name"] if d["kind"] == "company" else d["id"]: d for d in self.bundle["documents"]}

    def company(self, name):
        return self.companies[name]

    def doc(self, name):
        return self.docs[name]


_runs = {}


def run_of(key, paths, committees=()):
    if key not in _runs:
        _runs[key] = Run(paths, committees)
    return _runs[key]


@pytest.fixture(scope="session")
def spain():
    """The three Spain fixtures the site shows as its example."""
    return run_of("spain", sorted((SITE / "workbooks").glob("*.xlsx")))


@pytest.fixture(scope="session")
def sa062():
    """Example S.A. in template v0.62, recalculated (cached values present)."""
    return run_of("sa062", [FIXTURES / "FiLaby_workbook_v0.62_ExampleSA_recalculated.xlsx"])


@pytest.fixture(scope="session")
def c1_not_named():
    return run_of("c1nn", [FIXTURES / "test_C1_not_named_ExampleSA.xlsx"])


@pytest.fixture(scope="session")
def c1_smaller():
    return run_of("c1sm", [FIXTURES / "test_C1_names_smaller_loan_Logistica.xlsx"])


@pytest.fixture(scope="session")
def lender_combined():
    """D-156: Example S.A. v0.62; the lender's interest income and participation income are shown only together
    with other income (NOT_FOUND); it has no financial debt."""
    return run_of("lc", [FIXTURES / "FiLaby_workbook_v0.62_ExampleSA_lender_lines_combined.xlsx"])


@pytest.fixture(scope="session")
def country_not_stated():
    """D-157: Example S.A. v0.62; the lender of its only loan is not named and its country not stated."""
    return run_of("cns", [FIXTURES / "FiLaby_workbook_v0.62_ExampleSA_country_not_stated.xlsx"])


@pytest.fixture(scope="session")
def largest_domestic():
    """D-158: Ejemplo Logística with its domestic loan (P2, EUR 700 million) larger than the loan from abroad
    (P1, EUR 500 million, C1 by name): L1 is domestic, the test covers L2."""
    return run_of("ld", [FIXTURES / "FiLaby_fixture_EjemploLogistica_largest_loan_domestic.xlsx"])


@pytest.fixture(scope="session")
def rate_before_swaps():
    """D-159: Example S.A. v0.62; interest not reported; Terms states a weighted average rate before and after
    interest rate swaps."""
    return run_of("rbs", [FIXTURES / "FiLaby_workbook_v0.62_ExampleSA_rate_before_swaps.xlsx"])


@pytest.fixture(scope="session")
def cns_rate():
    """D-157 with D-159: lender not named, country not stated, interest not reported, fixed rate stated."""
    return run_of("cnsr", [FIXTURES / "FiLaby_workbook_v0.62_ExampleSA_country_not_stated_rate.xlsx"])


@pytest.fixture(scope="session")
def deposits_gaps():
    """D-160: Example S.A. v0.62 with a deposit in France whose interest is not reported (P2) and a loan to the
    parent repaid in 2023 (P3: "amount 0" in 2023 to 2025)."""
    return run_of("dg", [FIXTURES / "FiLaby_workbook_v0.62_ExampleSA_deposits_gaps.xlsx"])


@pytest.fixture(scope="session")
def germany_ranges():
    """Tests update 10: Example S.A. v0.62 moved to Germany (tax saving 30 per 100 of interest, stake 45%); the
    lender's tax known only as a range (D-156); a loan from the parent and a deposit in Germany."""
    return run_of("gr", [FIXTURES / "FiLaby_workbook_v0.62_ExampleSA_germany_ranges.xlsx"])


@pytest.fixture(scope="session")
def germany_gaps():
    """Tests update 12: germany_ranges with the parent's stake NOT_FOUND and the interest on the loan from the parent
    (P2) and on the deposit in Germany (P3) left empty."""
    return run_of("gg", [FIXTURES / "FiLaby_workbook_v0.62_ExampleSA_germany_gaps.xlsx"])


@pytest.fixture(scope="session")
def loss():
    """Example S.A. v0.62 with a loss in 2025 (EPS < 0)."""
    return run_of("loss", [FIXTURES / "FiLaby_workbook_v0.62_ExampleSA_loss.xlsx"])


@pytest.fixture(scope="session")
def team():
    folder = os.environ.get("FILABY_TEAM_DIR")
    if not folder:
        pytest.skip("FILABY_TEAM_DIR not set (local check with real team workbooks)")
    folder = Path(folder)
    return run_of("team", sorted((folder / "Company workbooks").glob("*.xlsx")),
                  sorted((folder / "Committee workbooks").glob("*.xlsx")))


# ---------------------------------------------------------------- reading documents

def cell_text(value):
    """A table cell or block is a string or a dict with 'text' (and a hidden 'reason')."""
    if isinstance(value, dict):
        return str(value.get("text", ""))
    return "" if value is None else str(value)


def blocks_text(blocks):
    out = []
    for b in blocks:
        if b.get("type") == "table":
            t = b["table"]
            out.append(" | ".join(cell_text(h) for h in t["headers"]))
            out.extend(" | ".join(cell_text(c) for c in row) for row in t["rows"])
            if t.get("caption"):
                out.append(cell_text(t["caption"]))
        else:
            out.append(cell_text(b.get("text")))
    return "\n".join(out)


def doc_text(doc):
    """All visible text of a document, one line per paragraph or table row."""
    parts = [cell_text(x) for x in doc.get("intro", [])]
    for s in doc["sections"]:
        parts.append(s["heading"])
        parts.append(blocks_text(s["blocks"]))
    return "\n".join(parts)


def intro_paragraph(doc, start):
    for p in doc.get("intro", []):
        if cell_text(p).startswith(start):
            return cell_text(p)
    raise AssertionError(f"No intro paragraph starts with {start!r}")


def section(doc, prefix):
    for s in doc["sections"]:
        if s["heading"].startswith(prefix):
            return s
    raise AssertionError(f"No section starts with {prefix!r}; headings: {[s['heading'] for s in doc['sections']]}")


def tables(sec):
    return [b["table"] for b in sec["blocks"] if b.get("type") == "table"]


def rows(table):
    return [[cell_text(c) for c in r] for r in table["rows"]]


def paragraph(sec, start):
    for b in sec["blocks"]:
        if b.get("type") != "table" and cell_text(b.get("text")).startswith(start):
            return cell_text(b.get("text"))
    raise AssertionError(f"No paragraph starts with {start!r}")


def norm(text):
    """Collapse whitespace and unify quotes and dashes, for comparisons of wording."""
    text = text.replace("’", "'").replace("“", '"').replace("”", '"').replace("–", "-")
    return re.sub(r"\s+", " ", text).strip()


def value(x):
    """A result as (low, high), or None."""
    from company import bounds
    return bounds(x)
