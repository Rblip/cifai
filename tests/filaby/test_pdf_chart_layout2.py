"""Update 9b, group 35 follow-up (D-180): what the first layout tests missed, seen in the rebuilt PDFs.
- no two texts overlap (a wrapped sublabel ran into the next row's label; company names in the ladder overlapped);
- every text lies within the drawing, and the drawing is at most 480 pt wide (results were cut off at the page edge);
- in the ladder, the company lines are drawn on top of the tracks (they were hidden behind them);
- the ladder shows each row's reference ("rate of the global minimum tax") and countries ("≈ France", …);
- the per-loan chart shows each row's sublabel.
"""
import pytest

from test_pdf_chart_layout import Geo, ladder, loans

MAX_WIDTH = 480


def boxes(g):
    return [(s, g.extent(s)) for s in g.strings]


def words(g):
    return [w.strip(",;:.") for w in " ".join(s.text for s in g.strings).split()]


@pytest.mark.parametrize("which", ["loans", "ladder"])
def test_no_overlapping_texts(spain, which):
    g = Geo(loans(spain) if which == "loans" else ladder(spain))
    bs = boxes(g)
    for i, (a, (al, ar, ab, at)) in enumerate(bs):
        for b, (bl, br, bb, bt) in bs[i + 1:]:
            overlap = min(ar, br) - max(al, bl) > 0.5 and min(at, bt) - max(ab, bb) > 0.5
            assert not overlap, f"{a.text!r} overlaps {b.text!r}"


@pytest.mark.parametrize("which", ["loans", "ladder"])
def test_texts_within_the_drawing(spain, which):
    import chart_pdf
    block = loans(spain) if which == "loans" else ladder(spain)
    d = chart_pdf.chart_flowable(block)
    assert d.width <= MAX_WIDTH, f"drawing {d.width} pt wide; at most {MAX_WIDTH} pt"
    g = Geo(block)
    for s, (l, r, lo, hi) in boxes(g):
        assert l >= -0.5 and r <= d.width + 0.5 and lo >= -0.5 and hi <= d.height + 0.5, f"{s.text!r} outside"


def test_ladder_lines_on_top_of_the_tracks(spain):
    b = ladder(spain)
    g = Geo(b)
    last_track = max(g.shapes.index(t) for t in g.tracks)
    xs = [g.xs(c["stake"]) for c in b["chart"]["panels"][0]["companies"]]
    lines = [l for l in g.ink_lines if any(abs(l.x1 - x) < 0.75 for x in xs)]
    assert lines and all(g.shapes.index(l) > last_track for l in lines)


def test_ladder_shows_references_and_countries(spain):
    b = ladder(spain)
    w = words(Geo(b))
    for r in b["chart"]["panels"][0]["rows"]:
        if r.get("reference"):
            assert all(x.strip(",;:.") in w for x in r["reference"].split()), r["reference"]
        for c in r["countries"]:
            assert all(x in w for x in c["name"].split()), c["name"]
    assert w.count("≈") + sum(x.startswith("≈") for x in w if x != "≈") >= 2


def test_loans_show_sublabels(spain):
    b = loans(spain)
    w = words(Geo(b))
    for r in b["chart"]["rows"]:
        assert all(x.strip(",;:.") in w for x in r["sublabel"].split()), r["label"]
