"""Tests update 15 (D-168, D-188): the pilot label, and IBM Plex Serif in the PDFs.

D-168: page headers read "FiLaby, 2025 · pilot assessment"; after the sentence on the FiLaby project, every page says
that the 2025 assessment is a pilot. D-188: the PDFs, charts included, use IBM Plex Serif (SIL Open Font License).
"""
import io

import pytest
from reportlab.pdfgen import canvas as rl_canvas

from conftest import ENGINE_DIR, SITE, doc_text, norm

HEADER = "FiLaby, 2025 · pilot assessment"
PILOT = ("The 2025 assessment is a pilot: the method is applied for the first time and may be revised after the "
         "comments of the companies assessed.")


def written_strings(doc, run, publication=True):
    import web_pdf
    seen = []
    original = rl_canvas.Canvas.drawString

    def spy(self, x, y, text, *a, **k):
        seen.append(str(text))
        return original(self, x, y, text, *a, **k)
    rl_canvas.Canvas.drawString = spy
    try:
        web_pdf.write_report_pdf(doc, io.BytesIO(), dataset=run.bundle, font_directory=ENGINE_DIR / "engine-fonts",
                                 publication=publication)
    finally:
        rl_canvas.Canvas.drawString = original
    return seen


@pytest.mark.parametrize("kind", ["company", "country", "overview"])
def test_pdf_header_is_pilot(spain, kind):
    doc = next(d for d in spain.bundle["documents"] if d["kind"] == kind)
    assert HEADER in written_strings(doc, spain)


@pytest.mark.parametrize("kind", ["company", "country", "overview"])
def test_pilot_sentence_on_every_page(spain, kind):
    doc = next(d for d in spain.bundle["documents"] if d["kind"] == kind)
    assert norm(PILOT) in norm(doc_text(doc))


def test_web_header_is_pilot():
    assert HEADER in (SITE / "app.js").read_text(encoding="utf-8")


def test_fonts_are_plex_serif():
    from reportlab.pdfbase.ttfonts import TTFont
    for face in ("Regular", "Bold", "Italic"):
        for folder in (ENGINE_DIR / "engine-fonts", SITE / "engine-fonts"):
            name = TTFont("t", str(folder / f"{face}.ttf")).face.name
            name = name.decode() if isinstance(name, bytes) else str(name)
            assert name.startswith("IBMPlexSerif"), (folder, face, name)
    for folder in (ENGINE_DIR / "engine-fonts", SITE / "engine-fonts"):
        assert "SIL Open Font License" in (folder / "LICENSE_IBM_PLEX.txt").read_text(encoding="utf-8")


def test_charts_use_the_page_font(spain):
    import chart_pdf
    import web_pdf
    doc = next(d for d in spain.bundle["documents"] if d["kind"] == "country")
    written_strings(doc, spain)
    body = web_pdf._styles(ENGINE_DIR / "engine-fonts")["body"].fontName
    assert chart_pdf.FONT == body and chart_pdf.BOLD != "Helvetica-Bold"
