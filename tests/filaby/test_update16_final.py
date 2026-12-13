"""Tests update 16 (D-189): final wording fixes found on the cohort's pages.

Short names after the first mention; amounts with one decimal in every year; the not-found terms name each position;
totals with a missing part are "not known"; full stops; the purpose of each year with its year and source; a unit with
every amount in section 2 of the country page.
"""
import re

import pytest

from conftest import doc_text, norm, rows, section, tables


def test_short_name_rule():
    from web_reports import short_name
    assert short_name("Dr. Ing. h.c. F. Porsche AG") == "Porsche AG"
    for name in ("SCHOTT Pharma AG & Co. KGaA", "Firma Oponiarska Dębica S.A.", "Example S.A.", "PCC Rokita S.A."):
        assert short_name(name) == name


def test_short_names_after_first_mention():
    from web_reports import short_names
    doc = {"title": "Dr. Ing. h.c. F. Porsche AG, 2025",
           "intro": ["The assessment covers Dr. Ing. h.c. F. Porsche AG."],
           "sections": [{"heading": "1", "blocks": [{"type": "paragraph", "text": "Dr. Ing. h.c. F. Porsche AG, D1: x. "
                                                     "Dr. Ing. h.c. F. Porsche AG, D2: y."}]}]}
    short_names([doc], ["Dr. Ing. h.c. F. Porsche AG"])
    assert doc["title"] == "Dr. Ing. h.c. F. Porsche AG, 2025"
    assert doc["intro"][0] == "The assessment covers Dr. Ing. h.c. F. Porsche AG (Porsche AG)."
    assert doc["sections"][0]["blocks"][0]["text"] == "Porsche AG, D1: x. Porsche AG, D2: y."


@pytest.mark.parametrize("name", ["Example S.A.", "Ejemplo Envases S.A.", "Ejemplo Logística S.A."])
def test_amounts_one_decimal_every_year(spain, name):
    for r in rows(tables(section(spain.doc(name), "3 "))[0]):
        for number in re.findall(r"\d[\d,]*\.\d+", r[2]):
            assert len(number.split(".")[1]) == 1, r[2]


def test_not_found_terms_name_each_position(spain):
    t = norm(doc_text(spain.doc("Ejemplo Envases S.A.")))
    m = re.search(r"Not found: ([^.]*)\.", t)
    assert m and "D1" in m.group(1) and m.group(1).count("L1") <= 2


def test_totals_with_a_missing_part_are_not_known(germany_gaps):
    doc = next(d for d in germany_gaps.bundle["documents"] if d["kind"] == "company")
    found = {r[0]: r for r in rows(tables(section(doc, "1 "))[0])}
    assert found["Interest on group loans, a year"][1] == "not known"
    tax = found["Corporate income tax saved by deducting that interest, a year"]
    assert tax[1] == "not known" and tax[3] == "Estimated at 30%; the interest on some loans is not found."


@pytest.mark.parametrize("name", ["Example S.A.", "Ejemplo Envases S.A.", "Ejemplo Logística S.A."])
def test_full_stops_and_labels(spain, name):
    t = norm(doc_text(spain.doc(name)))
    assert re.search(r"Own cash\. Cash at banks outside the group at year-end: EUR [\d.,]+ million\.", t)
    assert "Growth committee" not in t and ".;" not in t and "Not known" not in t


def test_section2_unit_with_every_amount(spain):
    t = norm(doc_text(spain.doc("country-es")))
    start = t.index("Group loans changed by")
    part = t[start:start + 400].split(" Deposits")[0]
    amounts = re.findall(r"EUR [+-]?[\d.,]*\d(?: million)?", part)
    assert len(amounts) >= 2, part
    for amount in amounts:
        assert amount.endswith("million"), amount


def test_purpose_in_a_year_without_a_rise(spain):
    """A purpose stated for a year in which group loans did not rise: printed with its year, quote and source
    (this path crashed on the cohort's workbooks)."""
    import copy
    from company_document import company_document
    c = copy.deepcopy(spain.company("Example S.A."))
    c["purposes"][2024] = {"value": "investment of surplus liquidity", "quote": "surplus liquidity was invested",
                           "doc_id": "EX_AR_2025", "page": 12}
    doc = company_document(c)
    notes = [n for s in doc["sections"] for n in s.get("notes", [])]
    assert any(n.startswith("Purpose: 2024: investment of surplus liquidity (“surplus liquidity was invested”; ")
               for n in notes), notes


def test_pdf_range_band_is_hatched(germany_ranges):
    """The PDF draws a break-even range as diagonal lines (hatched), not as one filled rectangle."""
    from reportlab.graphics.shapes import Line
    from chart_pdf import chart_flowable
    doc = next(d for d in germany_ranges.bundle["documents"] if d["kind"] == "country")
    block = next(b for b in section(doc, "The break-even stake")["blocks"] if b.get("type") == "chart")
    drawing = chart_flowable(block)
    diagonals = [s for s in drawing.contents if isinstance(s, Line) and s.x1 != s.x2 and s.y1 != s.y2]
    assert len(diagonals) >= 5
