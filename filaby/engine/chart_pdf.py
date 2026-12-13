"""D-178, D-180: the charts in the PDF.

chart_flowable(block) turns a chart block into a reportlab Drawing, drawn only from block["chart"]. Colours come
from the stylesheet through chart_html.style_tokens(). Layout (D-180): three columns (label, track, result); no text
over a track and no two texts overlapping; tracks of equal width from 0% to 100%; the shaded part from the break-even
stake to 100%; in the ladder, each company's line drawn on top of the tracks through all rows, its name and stake
centred above the first row; the axis directly under the last row. The drawing is at most 480 pt wide.
"""
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.pdfbase.pdfmetrics import stringWidth

from chart_html import style_tokens

WIDTH = 480
LABEL_W = 170
GAP = 8
TRACK_W = 190
X0 = LABEL_W + GAP
X100 = X0 + TRACK_W
RX = X100 + GAP
RES_W = WIDTH - RX
FS, SUB, LEAD = 7.5, 6.5, 9
FONT, BOLD = "Helvetica", "Helvetica-Bold"


def set_fonts(regular, bold):
    """D-188: draw the charts in the font of the page (registered by web_pdf)."""
    global FONT, BOLD
    FONT, BOLD = regular, bold
NAME_GAP = 0.2              # company names closer than this (share of the axis) go on separate lines


def _palette():
    t = style_tokens()
    pick = lambda name, default: colors.toColor(t.get(name) or default)
    return dict(ink=pick("--fl-ink", "#1A1D21"), muted=pick("--fl-muted", "#5A5F66"), line=pick("--fl-line", "#4A4F57"),
                track=pick("--fl-track", "#FAF9F6"), shade=pick("--fl-shade", "#C9CDD2"),
                rule=pick("--fl-rule", "#E6E3DA"))


def _wrap(text, width, font, size):
    lines, cur = [], ""
    for word in str(text).split():
        trial = (cur + " " + word).strip()
        if not cur or stringWidth(trial, font, size) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _flow(pieces, width, size):
    """Lay out (text, font) pieces left to right, wrapping at `width`; returns lines of (x, text, font)."""
    lines, line, x = [], [], 0.0
    for text, font in pieces:
        w = stringWidth(text, font, size)
        if line and x + w > width:
            lines.append(line)
            line, x = [], 0.0
        line.append((x, text, font))
        x += w + stringWidth(" ", font, size)
    if line:
        lines.append(line)
    return lines


def _row_text(row, kind):
    """The left column of a row: (text, font, size, colour key) lines."""
    out = [(l, FONT, FS, "ink") for l in _wrap(row["label"], LABEL_W, FONT, FS)]
    if kind == "loans":
        out += [(l, FONT, SUB, "muted") for l in _wrap(row.get("sublabel", ""), LABEL_W, FONT, SUB)]
    elif row.get("reference"):
        out += [(l, FONT, SUB, "muted") for l in _wrap(row["reference"], LABEL_W, FONT, SUB)]
    elif row.get("countries"):
        pieces = []
        for k, c in enumerate(row["countries"]):
            name = ("≈ " if c.get("approx") else "") + c["name"] + ("," if k < len(row["countries"]) - 1 else "")
            pieces.append((name, BOLD if c.get("bold") else FONT))
        out += [("flow", line, SUB, "muted") for line in _flow(pieces, LABEL_W, SUB)]
    return out


def _levels(companies):
    """Stack names whose stakes lie closer than NAME_GAP: level 0 is nearest the rows."""
    placed, level = [], {}
    for co in sorted(companies, key=lambda c: c["stake"]):
        lvl = 0
        while any(abs(co["stake"] - s) < NAME_GAP and l == lvl for s, l in placed):
            lvl += 1
        placed.append((co["stake"], lvl))
        level[co["name"]] = lvl
    return level


def _rows(d, top, rows, kind, pal, stake_lines):
    """Draw the rows from `top` downwards; returns (y below the last row, list of track rectangles)."""
    y, tracks = top, []
    for row in rows:
        left = _row_text(row, kind)
        right = _wrap(row["result"], RES_W, BOLD, FS)
        h = max(20, max(len(left), len(right)) * LEAD + 6)
        d.add(Line(0, y, WIDTH, y, strokeColor=pal["rule"], strokeWidth=0.5))
        ty, th = y - h + 3, h - 6
        d.add(Rect(X0, ty, TRACK_W, th, fillColor=pal["track"], strokeColor=None))
        tracks.append((ty, th))
        b = row["break_even"]
        if isinstance(b, dict):
            lo, hi = b["low"], min(b["high"], 1.0)
            if hi > lo:
                # D-189: a range is a hatched band (diagonal lines clipped to the band), as on the web page
                x1, x2, y1, y2 = X0 + TRACK_W * lo, X0 + TRACK_W * hi, ty + 3, ty + th - 3
                d.add(Rect(x1, y1, x2 - x1, y2 - y1, fillColor=None, strokeColor=pal["shade"], strokeWidth=0.6))
                c = x1 - y2            # lines y = x - c; c runs from the top-left to the bottom-right corner
                while c < x2 - y1:
                    a, z = max(x1, y1 + c), min(x2, y2 + c)
                    if z > a:
                        d.add(Line(a, a - c, z, z - c, strokeColor=pal["shade"], strokeWidth=1.1))
                    c += 3.5
        elif b < 1:
            d.add(Rect(X0 + TRACK_W * b, ty + 3, TRACK_W * (1 - b), th - 6, fillColor=pal["shade"], strokeColor=None))
            d.add(Line(X0 + TRACK_W * b, ty + 3, X0 + TRACK_W * b, ty + th - 3, strokeColor=pal["line"],
                       strokeWidth=1.2))
        if stake_lines:
            x = X0 + TRACK_W * row["stake"]
            d.add(Line(x, ty + 1, x, ty + th - 1, strokeColor=pal["ink"], strokeWidth=2))
        yy = y - LEAD
        for text, font, size, col in left:
            if text == "flow":
                for x, t, f in font:
                    d.add(String(x, yy, t, fontName=f, fontSize=size, fillColor=pal[col]))
            else:
                d.add(String(0, yy, text, fontName=font, fontSize=size, fillColor=pal[col]))
            yy -= LEAD
        yy = y - LEAD
        for text in right:
            d.add(String(RX, yy, text, fontName=BOLD, fontSize=FS, fillColor=pal["ink"]))
            yy -= LEAD
        y -= h
    return y, tracks


def _axis(d, y, pal):
    y -= 4
    d.add(Line(X0, y, X100, y, strokeColor=pal["ink"], strokeWidth=0.8))
    for v in (0, 25, 50, 75, 100):
        x = X0 + TRACK_W * v / 100
        d.add(Line(x, y, x, y - 3, strokeColor=pal["ink"], strokeWidth=0.8))
        d.add(String(x, y - 11, f"{v}%", fontName=FONT, fontSize=SUB, fillColor=pal["muted"], textAnchor="middle"))
    d.add(String(X0 + TRACK_W / 2, y - 21, "group's stake in the borrower", fontName=FONT, fontSize=SUB,
                 fillColor=pal["muted"], textAnchor="middle"))
    return y - 26


def _height(rows, kind):
    total = 0
    for row in rows:
        left = _row_text(row, kind)
        right = _wrap(row["result"], RES_W, BOLD, FS)
        total += max(20, max(len(left), len(right)) * LEAD + 6)
    return total


def _loans(chart, pal):
    rows = chart.get("rows") or []
    if not rows:
        return None
    d = Drawing(WIDTH, _height(rows, "loans") + 30)
    y, _ = _rows(d, d.height, rows, "loans", pal, stake_lines=True)
    _axis(d, y, pal)
    return d


def _ladder(chart, pal):
    panels = chart.get("panels") or []
    if not panels:
        return None
    plan = []
    for p in panels:
        lv = _levels(p["companies"])
        n = (max(lv.values()) + 1) if lv else 0
        plan.append((p, lv, n, 14 + n * 10 + 4 + _height(p["rows"], "ladder") + 30 + 10))
    d = Drawing(WIDTH, sum(h for *_, h in plan))
    y = d.height
    for p, lv, n, _h in plan:
        y -= 11
        d.add(String(0, y, p["country"], fontName=BOLD, fontSize=FS + 1, fillColor=pal["ink"]))
        d.add(String(stringWidth(p["country"], BOLD, FS + 1) + 8, y, p["saving"], fontName=FONT, fontSize=FS,
                     fillColor=pal["muted"]))
        y -= 3
        top = y - n * 10 - 4
        for co in p["companies"]:
            x = X0 + TRACK_W * co["stake"]
            d.add(String(x, top + 3 + lv[co["name"]] * 10, f'{co["name"]} {round(100 * co["stake"])}%', fontName=BOLD,
                         fontSize=FS - 0.5, fillColor=pal["ink"], textAnchor="middle"))
        bottom, _tracks = _rows(d, top, p["rows"], "ladder", pal, stake_lines=False)
        for co in p["companies"]:            # on top of the tracks, through all rows
            x = X0 + TRACK_W * co["stake"]
            d.add(Line(x, bottom + 3, x, top - 3, strokeColor=pal["ink"], strokeWidth=1.2))
        y = _axis(d, bottom, pal) - 10
    return d


def chart_flowable(block):
    """A reportlab Drawing for a chart block, or None if it has nothing to draw."""
    chart = block.get("chart") or {}
    pal = _palette()
    if chart.get("kind") == "break_even_loans":
        return _loans(chart, pal)
    if chart.get("kind") == "break_even_ladder":
        return _ladder(chart, pal)
    return None
