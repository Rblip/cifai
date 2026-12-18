"""Update 9, group 35 (D-179): where things sit in the PDF charts (method specification, section "Charts",
"Drawing in the PDF"). Checked on the reportlab Drawing that chart_pdf.chart_flowable() returns:
- the track of each row is a Rect filled with --fl-track; all tracks share the same x and width (0% to 100%);
- the shaded part is a Rect filled with --fl-shade, from the break-even stake to the end of the track (100%);
- no text lies over a track: within a row, labels end left of the track, results start right of it;
- the axis ticks 0% ... 100% sit under the tracks, centred on their positions, close to the last row;
- per-loan chart: one stake line (--fl-ink) per row at the group's stake;
- rate ladder: one line per company through all rows, with the company's name above the first row, centred on it.
"""
import pytest

from conftest import section

TOL = 0.75


def chart_block(doc, prefix):
    return next(b for b in section(doc, prefix)["blocks"] if b.get("type") == "chart")


def flat(drawing):
    from reportlab.graphics.shapes import Group
    out = []
    def walk(node):
        for s in getattr(node, "contents", []):
            walk(s) if isinstance(s, Group) else out.append(s)
    walk(drawing)
    return out


class Geo:
    def __init__(self, block):
        import chart_pdf, chart_html
        from reportlab.graphics.shapes import Rect, Line, String
        from reportlab.lib import colors
        tok = chart_html.style_tokens()
        hexv = lambda v: colors.toColor(tok[v]).hexval()
        self.shapes = flat(chart_pdf.chart_flowable(block))
        fill = lambda s: s.fillColor.hexval() if getattr(s, "fillColor", None) is not None else None
        stroke = lambda s: s.strokeColor.hexval() if getattr(s, "strokeColor", None) is not None else None
        self.tracks = sorted([s for s in self.shapes if isinstance(s, Rect) and fill(s) == hexv("--fl-track")],
                             key=lambda r: -r.y)
        self.shades = [s for s in self.shapes if isinstance(s, Rect) and fill(s) == hexv("--fl-shade")]
        self.ink_lines = [s for s in self.shapes if isinstance(s, Line) and stroke(s) == hexv("--fl-ink")
                          and abs(s.x1 - s.x2) < 0.01 and abs(s.y2 - s.y1) > 4]
        self.strings = [s for s in self.shapes if isinstance(s, String)]
        assert self.tracks, "no track rectangles filled with --fl-track"
        self.x0, self.x100 = self.tracks[0].x, self.tracks[0].x + self.tracks[0].width

    def xs(self, share):
        return self.x0 + share * (self.x100 - self.x0)

    @staticmethod
    def extent(s):
        from reportlab.pdfbase.pdfmetrics import stringWidth
        w = stringWidth(s.text, s.fontName, s.fontSize)
        a = getattr(s, "textAnchor", "start")
        left = s.x if a == "start" else (s.x - w / 2 if a == "middle" else s.x - w)
        return left, left + w, s.y - 0.2 * s.fontSize, s.y + 0.8 * s.fontSize

    def track_of(self, y):
        """The track whose vertical band contains y (the shading and stake lines lie inside their track)."""
        return next((t for t in self.tracks if t.y - TOL <= y <= t.y + t.height + TOL), None)


def loans(spain):
    return chart_block(spain.doc("country-es"), "The break-even stake")


def ladder(spain):
    ov = next(d for d in spain.bundle["documents"] if d["kind"] == "overview")
    return chart_block(ov, "3 Tax")


@pytest.mark.parametrize("which", ["loans", "ladder"])
def test_tracks_aligned(spain, which):
    g = Geo(loans(spain) if which == "loans" else ladder(spain))
    n = len(loans(spain)["chart"]["rows"]) if which == "loans" else 6
    assert len(g.tracks) == n
    assert all(abs(t.x - g.x0) < TOL and abs(t.x + t.width - g.x100) < TOL for t in g.tracks)


@pytest.mark.parametrize("which", ["loans", "ladder"])
def test_shading_from_break_even_to_100(spain, which):
    b = loans(spain) if which == "loans" else ladder(spain)
    g = Geo(b)
    rows = b["chart"]["rows"] if which == "loans" else b["chart"]["panels"][0]["rows"]
    want = sorted(r["break_even"] for r in rows if not isinstance(r["break_even"], dict) and r["break_even"] < 1)
    assert len(g.shades) == len(want)
    lefts = sorted((s.x - g.x0) / (g.x100 - g.x0) for s in g.shades)
    assert [round(v, 2) for v in lefts] == [round(v, 2) for v in want]
    assert all(abs(s.x + s.width - g.x100) < TOL for s in g.shades), "shading must end at 100%"
    assert all(g.track_of(s.y + s.height / 2) is not None for s in g.shades)


@pytest.mark.parametrize("which", ["loans", "ladder"])
def test_no_text_over_a_track(spain, which):
    g = Geo(loans(spain) if which == "loans" else ladder(spain))
    for s in g.strings:
        l, r, lo, hi = g.extent(s)
        for t in g.tracks:
            if hi > t.y + TOL and lo < t.y + t.height - TOL:          # same height as the track
                assert r <= g.x0 + TOL or l >= g.x100 - TOL, f"text over the track: {s.text!r}"


@pytest.mark.parametrize("which", ["loans", "ladder"])
def test_axis_under_the_rows(spain, which):
    g = Geo(loans(spain) if which == "loans" else ladder(spain))
    ticks = {s.text: s for s in g.strings if s.text in ("0%", "25%", "50%", "75%", "100%")}
    assert set(ticks) == {"0%", "25%", "50%", "75%", "100%"}
    lowest = min(t.y for t in g.tracks)
    for v, s in ticks.items():
        l, r, lo, hi = g.extent(s)
        assert abs((l + r) / 2 - g.xs(int(v[:-1]) / 100)) < 1.0, v
        assert hi <= lowest and lowest - hi <= 30, f"axis label {v} not just under the last row"


def test_loans_stake_lines(spain):
    b = loans(spain)
    g = Geo(b)
    for r, t in zip(b["chart"]["rows"], g.tracks):
        inside = [l for l in g.ink_lines if g.track_of((l.y1 + l.y2) / 2) is t]
        assert len(inside) == 1 and abs(inside[0].x1 - g.xs(r["stake"])) < TOL, r["label"]


def test_ladder_company_lines_and_names(spain):
    b = ladder(spain)
    g = Geo(b)
    top = max(t.y + t.height for t in g.tracks)
    bottom = min(t.y for t in g.tracks)
    for co in b["chart"]["panels"][0]["companies"]:
        x = g.xs(co["stake"])
        lines = [l for l in g.ink_lines if abs(l.x1 - x) < TOL and min(l.y1, l.y2) <= bottom + TOL
                 and max(l.y1, l.y2) >= top - TOL]
        assert lines, f"no line through all rows for {co['name']}"
        names = [s for s in g.strings if co["name"] in s.text]
        assert names, co["name"]
        l, r, lo, hi = g.extent(names[0])
        assert abs((l + r) / 2 - x) < 1.0 and lo >= top - TOL, f"name of {co['name']} not above its line"
