"""Tests update 14 (D-186): markers for missing information students must correct; the published version.

A value is marked (flag) where its trace points to an empty workbook cell, or to NOT_FOUND on an item that must exist
by logic (markers.MUST_EXIST_*). NOT_FOUND on an item that may not exist (a clause on sale or early repayment, the
lender's own accounts) is not marked. The draft PDF shows the markers and the notes on reported figures; the
published PDF shows neither. The Spain example is published as is.
"""
import io
from pathlib import Path

import pytest

from conftest import ENGINE_DIR, SITE


def values(run):
    out = []

    def walk(v):
        if isinstance(v, dict):
            if v.get("causes") or v.get("flag"):
                out.append(v)
            for k, x in v.items():
                if k != "causes":
                    walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    for d in run.bundle["documents"]:
        walk(d)
    return out


def company(run):
    return next(d for d in run.bundle["documents"] if d["kind"] == "company")


def test_stake_not_found_is_marked(germany_gaps):
    """The parent's stake must exist: NOT_FOUND is marked."""
    card = next(m for m in company(germany_gaps)["metrics"] if m["label"] == "Parent’s stake")
    assert card["trace"].get("flag") is True


def test_empty_interest_is_marked(germany_gaps):
    marked = [v for v in values(germany_gaps) if v.get("flag")]
    assert any(c.get("field") == "int_group" and c.get("position") == "P2" for v in marked for c in v["causes"])


OPTIONAL = {("Terms", "ending_early"), ("Terms", "sale")}


@pytest.mark.parametrize("fixture", ["spain", "deposits_gaps", "germany_ranges", "lender_combined", "country_not_stated"])
def test_optional_not_found_is_not_marked(request, fixture):
    """A value whose causes are only NOT_FOUND on items that may not exist carries no marker."""
    run = request.getfixturevalue(fixture)
    for v in values(run):
        causes = v.get("causes") or []
        if causes and all((c.get("sheet"), c.get("field")) in OPTIONAL and c.get("category") == "not_found"
                          for c in causes) and "not entered" not in str(v.get("text", "")):
            assert not v.get("flag"), v


def test_flag_counts(germany_gaps, spain):
    assert company(germany_gaps)["flags"] > 0
    assert next(d for d in spain.bundle["documents"] if d["id"] == "company-example-s-a")["flags"] == 0


def printed(doc, run, publication):
    import web_pdf
    seen = []
    original = web_pdf.Paragraph

    def spy(text, *a, **k):
        seen.append(str(text))
        return original(text, *a, **k)
    web_pdf.Paragraph = spy
    try:
        web_pdf.write_report_pdf(doc, io.BytesIO(), dataset=run.bundle, font_directory=ENGINE_DIR / "engine-fonts",
                                 publication=publication)
    finally:
        web_pdf.Paragraph = original
    return "\n".join(seen)


def test_draft_pdf_has_markers_and_notes(germany_gaps):
    t = printed(company(germany_gaps), germany_gaps, publication=False)
    assert "•" in t and "Notes on reported figures" in t and "Draft for checking" in t   # D-188: • in Plex Mono


def test_published_pdf_has_neither(germany_gaps):
    t = printed(company(germany_gaps), germany_gaps, publication=True)
    assert "•" not in t and "●" not in t and "Notes on reported figures" not in t and "Draft" not in t
    assert "[1]" not in t


def test_teams_get_both_pdfs(germany_gaps, tmp_path):
    from web_reports import save_report_files
    import copy
    bundle = copy.deepcopy(germany_gaps.bundle)
    bundle["dataset"] = "teams"
    save_report_files(tmp_path, bundle, font_directory=ENGINE_DIR / "engine-fonts")
    doc = bundle["documents"][0]
    assert (tmp_path / doc["pdf"]).is_file() and (tmp_path / doc["pdf_publication"]).is_file()


def test_example_is_published_only():
    pdfs = sorted(p.name for p in (SITE / "pdf").glob("*.pdf"))
    assert pdfs and not any("publication" in n for n in pdfs)


def test_web_switch():
    js = (SITE / "app.js").read_text(encoding="utf-8")
    assert "Published version" in js and "isPublication()" in js and "pdf_publication" in js
    client = (SITE / "pages-client.js").read_text(encoding="utf-8")
    assert '"-publication"' in client
