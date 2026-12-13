"""Tests update 11 (D-183): the PDFs use the type sizes of the reference documents, and neither the PDFs nor the web
pages list the workbook sources (they stay in the workbooks)."""
import io
import re
from pathlib import Path

import pytest

from conftest import ENGINE_DIR, SITE


def styles():
    from web_pdf import _styles
    return _styles(ENGINE_DIR / "engine-fonts")


@pytest.mark.parametrize("name,size,leading", [
    ("title", 12, 14.5), ("heading", 9, 11), ("body", 9, 11), ("caption", 9, 11),
    ("note", 8, 9.5), ("cell", 8, 9.5), ("column", 8, 9.5), ("source", 8, 9.5), ("footnote", 8, 9.5),
])
def test_reference_type_sizes(name, size, leading):
    s = styles()[name]
    assert (s.fontSize, s.leading) == (size, leading)


@pytest.mark.parametrize("name", ["title", "heading", "caption", "column"])
def test_bold_styles(name):
    s = styles()
    assert s[name].fontName == s["body"].fontName.replace("Text", "Bold")


def test_no_workbook_sources_in_pdf(spain):
    """A company document whose bundle still carries evidence prints no workbook sources."""
    from web_pdf import write_report_pdf
    doc = next(d for d in spain.bundle["documents"] if d["kind"] == "company")
    doc = {**doc, "evidence": [{"sheet": "Values", "row": 6, "field": "MARKER-XYZ", "value": 1}]}
    printed = []
    import web_pdf
    original = web_pdf.Paragraph

    def spy(text, *args, **kwargs):
        printed.append(str(text))
        return original(text, *args, **kwargs)

    web_pdf.Paragraph = spy
    try:
        write_report_pdf(doc, io.BytesIO(), dataset=spain.bundle, font_directory=ENGINE_DIR / "engine-fonts")
    finally:
        web_pdf.Paragraph = original
    joined = "\n".join(printed)
    assert "Workbook sources" not in joined and "MARKER-XYZ" not in joined


def test_no_workbook_sources_on_web():
    js = (SITE / "app.js").read_text(encoding="utf-8")
    assert "Workbook sources" not in js


def pages(pdf):
    return int(re.search(rb"/Count (\d+)", pdf.read_bytes()).group(1))


@pytest.mark.parametrize("name,limit", [
    ("company-example-s-a.pdf", 3), ("company-ejemplo-envases-s-a.pdf", 3), ("company-ejemplo-logistica-s-a.pdf", 3),
    ("country-es.pdf", 3), ("overview.pdf", 2),
])
def test_page_counts(name, limit):
    """Upper bounds for the Spain example after D-183 (reference: about two pages each)."""
    assert pages(SITE / "pdf" / name) <= limit
