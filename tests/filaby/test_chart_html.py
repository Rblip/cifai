"""D-178: how the charts and the diagram are drawn as HTML (method specification, section "Charts", "Drawing").

The engine draws every chart block into "html": a well-formed fragment that uses only the fixed class names and the
custom properties --fl-x, --fl-w, --fl-level, --fl-levels for positions. Nothing in it decides how it looks: colours,
fonts and line widths come only from filaby/assets/filaby-charts.css, whose :root block holds every colour.
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from conftest import ENGINE_DIR, SITE, section

CSS = SITE / "assets" / "filaby-charts.css"
DIAGRAMS = [SITE / "assets" / f"diagram-cross-border-{n}.svg" for n in (5, 25)]
VARIABLES = ["--fl-ink", "--fl-muted", "--fl-line", "--fl-track", "--fl-rule", "--fl-shade", "--fl-hatch", "--fl-box",
             "--fl-box-edge", "--fl-box-main", "--fl-box-authority", "--fl-group", "--fl-font", "--fl-font-size",
             "--fl-strong"]
FORBIDDEN = {"fill", "stroke", "stroke-width", "stroke-dasharray", "color", "bgcolor", "opacity", "font-family",
             "font-size", "font-weight"}
STYLE_OK = re.compile(r"^\s*(--fl-(x|w|level|levels)\s*:\s*[\d.]+%?\s*;?\s*)+$")


def blocks(doc, prefix):
    return [b for b in section(doc, prefix)["blocks"] if b.get("type") == "chart"]


def html_of(block):
    assert isinstance(block.get("html"), str) and block["html"].strip(), "chart block without html"
    return ET.fromstring(block["html"])


def classes(el):
    return set((el.get("class") or "").split())


def find(root, cls):
    return [el for el in root.iter() if cls in classes(el)]


def text(el):
    return "".join(el.itertext()).strip()


def xpos(el, var="--fl-x"):
    m = re.search(var + r"\s*:\s*([\d.]+)%", el.get("style") or "")
    return round(float(m.group(1)), 2) if m else None


def loans(spain):
    b = blocks(spain.doc("country-es"), "The break-even stake")[0]
    return b, html_of(b)


def ladder(spain):
    ov = next(d for d in spain.bundle["documents"] if d["kind"] == "overview")
    b = blocks(ov, "3 Tax")[0]
    return b, html_of(b)


def check_clean(root):
    for el in root.iter():
        bad = FORBIDDEN & {k.split("}")[-1] for k in el.attrib}
        assert not bad, (el.tag, bad)
        st = el.get("style")
        assert st is None or STYLE_OK.match(st), st
    assert not re.search(r"#[0-9A-Fa-f]{3,8}\b|rgba?\(", ET.tostring(root, encoding="unicode"))


# ------------------------------------------------------------------ the per-loan chart

def test_loans_structure(spain):
    b, root = loans(spain)
    assert {"fl-chart", "fl-loans"} <= classes(root)
    rows = find(root, "fl-row")
    assert len(rows) == len(b["chart"]["rows"]) == 2
    assert text(find(root, "fl-text")[0]) == b["text"]


def test_loans_rows(spain):
    _, root = loans(spain)
    r1, r2 = find(root, "fl-row")
    assert text(find(r1, "fl-label")[0]).startswith("Example S.A.")
    assert text(find(r1, "fl-sub")[0]) == ("loan from Example Finance B.V. (the Netherlands); the lender pays 6 on 100 "
                                            "of interest")
    assert xpos(find(r1, "fl-shade")[0]) == 24 and xpos(find(r1, "fl-stake")[0]) == 70
    assert text(find(r1, "fl-result")[0]) == "gains above 24%: the group owns 70%, so the loan lowers the group's tax"
    assert find(r2, "fl-shade") == [] and xpos(find(r2, "fl-stake")[0]) == 60
    assert "fl-no" in classes(find(r2, "fl-result")[0])


def test_loans_axis(spain):
    _, root = loans(spain)
    ticks = find(root, "fl-tick")
    assert [xpos(t) for t in ticks] == [0, 25, 50, 75, 100] and [text(t) for t in ticks] == ["0%", "25%", "50%", "75%", "100%"]
    assert text(find(root, "fl-axis-label")[0]) == "group's stake in the borrower"


def test_loans_clean(spain):
    check_clean(loans(spain)[1])


# ------------------------------------------------------------------ the rate ladder

def test_ladder_structure(spain):
    b, root = ladder(spain)
    assert {"fl-chart", "fl-ladder"} <= classes(root)
    panels = find(root, "fl-panel")
    assert len(panels) == 1
    assert text(find(panels[0], "fl-panel-title")[0]) == "Spain"
    assert text(find(panels[0], "fl-saving")[0]) == "the borrowing company saves 25 per 100 of interest"
    assert text(find(root, "fl-text")[0]) == b["text"]


def test_ladder_companies(spain):
    _, root = ladder(spain)
    comps = find(root, "fl-company")
    assert [text(c) for c in comps] == ["Example S.A. 70%", "Ejemplo Envases S.A. 60%", "Ejemplo Logística S.A. 55%"]
    assert [xpos(c) for c in comps] == [70, 60, 55]


def test_ladder_rows(spain):
    _, root = ladder(spain)
    rows = find(root, "fl-row")
    assert len(rows) == 6
    assert [xpos(find(r, "fl-shade")[0]) if find(r, "fl-shade") else None for r in rows] == [20, 40, 60, 80, None, None]
    assert all(sorted(xpos(l) for l in find(r, "fl-company-line")) == [55, 60, 70] for r in rows)
    assert text(find(rows[2], "fl-reference")[0]) == "rate of the global minimum tax"
    cs = find(rows[4], "fl-country")
    assert [text(c) for c in cs] == ["≈ France", "≈ the Netherlands", "the United States"]
    assert all("fl-bold" in classes(c) for c in cs) and ["fl-approx" in classes(c) for c in cs] == [True, True, False]
    assert ["fl-no" in classes(find(r, "fl-result")[0]) for r in rows] == [False, False, False, False, True, True]


def test_ladder_clean(spain):
    check_clean(ladder(spain)[1])


# ------------------------------------------------------------------ the stylesheet and the assets

def css():
    return CSS.read_text(encoding="utf-8")


def test_css_variables():
    root = re.search(r":root\s*\{(.*?)\}", css(), re.S).group(1)
    for v in VARIABLES:
        assert re.search(re.escape(v) + r"\s*:", root), v


def test_css_colours_only_in_root():
    rest = re.sub(r":root\s*\{.*?\}", "", re.sub(r"/\*.*?\*/", "", css(), flags=re.S), count=1, flags=re.S)
    assert not re.search(r"#[0-9A-Fa-f]{3,8}\b|rgba?\(|hsla?\(", rest)


def test_css_covers_every_class(spain):
    used = set()
    for _, root in (loans(spain), ladder(spain)):
        for el in root.iter():
            used |= classes(el)
    for p in DIAGRAMS:
        for el in ET.parse(p).getroot().iter():
            used |= classes(el)
    missing = [c for c in sorted(used) if not re.search(r"\." + re.escape(c) + r"(?![\w-])", css())]
    assert missing == []


def test_web_page_links_stylesheet():
    assert "assets/filaby-charts.css" in (SITE / "index.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("path", DIAGRAMS, ids=["lender-5", "lender-25"])
def test_diagram_assets(path):
    root = ET.parse(path).getroot()
    assert root.tag.endswith("svg") and "fl-diagram" in classes(root) and root.get("aria-label")
    for cls in ("fl-dg-band", "fl-dg-saving", "fl-dg-tax", "fl-dg-box", "fl-dg-own", "fl-dg-flow"):
        assert find(root, cls), cls
    check_clean(root)


def test_pdf_uses_the_stylesheet_values():
    """The PDF reads its chart colours from the stylesheet, not from its own constants."""
    import chart_html
    tokens = chart_html.style_tokens()
    assert set(VARIABLES) <= set(tokens)
    assert tokens["--fl-shade"] == re.search(r"--fl-shade\s*:\s*([^;]+);", css()).group(1).strip()
    assert "style_tokens" in (Path(ENGINE_DIR) / "web_pdf.py").read_text(encoding="utf-8")


# ------------------------------------------------------------------ the PDF draws the charts (group 34)

def shapes(drawing):
    from reportlab.graphics.shapes import Group
    out = []
    def walk(node):
        for s in getattr(node, "contents", []):
            if isinstance(s, Group):
                walk(s)
            else:
                out.append(s)
    walk(drawing)
    return out


def drawn(block):
    import chart_pdf
    from reportlab.graphics.shapes import Drawing, Rect, String
    from reportlab.lib import colors
    d = chart_pdf.chart_flowable(block)
    assert isinstance(d, Drawing)
    sh = shapes(d)
    words = " ".join(s.text for s in sh if isinstance(s, String))
    shade = colors.toColor(__import__("chart_html").style_tokens()["--fl-shade"])
    shaded = [s for s in sh if isinstance(s, Rect) and s.fillColor is not None and s.fillColor.hexval() == shade.hexval()]
    return words, shaded


def has_words(words, phrase):
    w = words.split()
    return all(x in w for x in phrase.split())


def test_pdf_draws_loans(spain):
    b, _ = loans(spain)
    words, shaded = drawn(b)
    for r in b["chart"]["rows"]:
        assert r["label"] in words and has_words(words, r["result"]), r["label"]
    assert has_words(words, "group's stake in the borrower") and "100%" in words.split()
    assert len(shaded) == 1          # only Example S.A. (break-even 24%); Ejemplo Envases is above 100%


def test_pdf_draws_ladder(spain):
    b, _ = ladder(spain)
    words, shaded = drawn(b)
    p = b["chart"]["panels"][0]
    assert "Spain" in words.split() and has_words(words, p["saving"])
    for r in p["rows"]:
        assert has_words(words, r["label"]) and has_words(words, r["result"])
    for c in p["companies"]:
        assert has_words(words, c["name"])
    assert len(shaded) == 4          # rows 5, 10, 15, 20; rows 25 and 30: no stake is enough


def test_pdf_uses_chart_flowable():
    src = (Path(ENGINE_DIR) / "web_pdf.py").read_text(encoding="utf-8")
    assert "chart_flowable" in src
