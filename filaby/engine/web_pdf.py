"""Print one generated FiLaby report to a selectable local PDF.

Input is the same document dictionary that the browser reads. Output is a file or
an open binary stream. 1. Set up print typography. 2. Lay out report tables and
missing-input references. 3. Print the report (the workbook sources stay in the workbooks).
"""
from functools import lru_cache
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
from threading import RLock

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    CondPageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)
from reportlab.graphics.shapes import Line, Polygon
# D-178: chart_pdf uses style_tokens from chart_html
from chart_html import style_tokens  # noqa: F401


# 1. Embed a Unicode font so names, currencies and citations remain selectable.
INK = colors.HexColor("#241d2c")
PURPLE = colors.HexColor("#563177")
MUTED = colors.HexColor("#514b57")
RULE = colors.HexColor("#d8d1df")
PALE = colors.HexColor("#f1edf4")
WIDTH = A4[0] - 96
FONT_LOCK = RLock()


@lru_cache(maxsize=4)
def _styles(font_directory=None):
    candidates = [
        (Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", "segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf"),
        (Path("/usr/share/fonts/truetype/dejavu"), "DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf"),
        (Path("/System/Library/Fonts/Supplemental"), "Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf"),
        (Path(reportlab.__file__).parent / "fonts", "Vera.ttf", "VeraBd.ttf", "VeraIt.ttf"),
    ]
    prefix = "FiLaby"
    if font_directory is not None:
        folder = Path(font_directory)
        files = ("Regular.ttf", "Bold.ttf", "Italic.ttf")
        if not all((folder / f).is_file() for f in files):
            raise ValueError("The portable PDF font files are missing.")
        digest = sha256()
        for filename in files:
            digest.update((folder / filename).read_bytes())
        prefix += digest.hexdigest()[:14]
        candidates = [(folder, *files)]
    regular_name, bold_name, italic_name = (prefix + face for face in ("Text", "Bold", "Italic"))
    for folder, regular, bold, italic in candidates:
        if all((folder / f).is_file() for f in (regular, bold, italic)):
            for name, font in zip((regular_name, bold_name, italic_name), (regular, bold, italic)):
                pdfmetrics.registerFont(TTFont(name, str(folder / font)))
            pdfmetrics.registerFontFamily(regular_name, normal=regular_name, bold=bold_name,
                                          italic=italic_name, boldItalic=bold_name)
            break
    # D-183: the type sizes of the reference documents (body 9/11 pt; tables and notes 8/9.5 pt; title 12 pt)
    base = dict(fontName=regular_name, textColor=INK, fontSize=9, leading=11,
                spaceAfter=4, alignment=TA_LEFT, splitLongWords=True)
    styles = {}
    def style(name, **changes):
        styles[name] = ParagraphStyle(name, **{**base, **changes})
    style("body")
    style("title", fontName=bold_name, fontSize=12, leading=14.5, spaceAfter=8, textColor=INK)
    style("heading", fontName=bold_name, fontSize=9, leading=11, textColor=PURPLE,
          spaceBefore=9, spaceAfter=4)
    style("caption", fontName=bold_name, fontSize=9, leading=11, spaceBefore=4,
          spaceAfter=3)
    style("note", fontSize=8, leading=9.5, textColor=MUTED, spaceAfter=3)
    style("cell", fontSize=8, leading=9.5, spaceAfter=0)
    style("column", fontName=bold_name, fontSize=8, leading=9.5, spaceAfter=0)
    style("metric", fontName=bold_name, fontSize=11, leading=13, spaceAfter=1, textColor=PURPLE)
    style("source", fontSize=8, leading=9.5, spaceAfter=3)
    style("footnote", fontSize=8, leading=9.5, spaceAfter=1.5)
    return styles


def _text(value):
    if isinstance(value, dict):
        return str(value.get("text", ""))
    return "" if value is None else str(value)


def _xml(value):
    # XML control bytes can occur in workbook notes copied from a report.
    return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", _text(value))).replace("\n", "<br/>")


def _safe_note(value):
    text = re.sub(r'(?:[A-Z]:[\\/]|\\\\)[^\n;"]*?[\\/]([^\\/\n;"]+\.(?:pdf|xlsx?|csv|docx?|txt))\b',
                  r'\1', _text(value), flags=re.I)
    return re.sub(r'(?:[A-Z]:[\\/]|\\\\)[^\n;"]*', '[local folder]', text, flags=re.I)


# 2. Preserve group rows, column spans, and the links between displayed amounts
# and their explanations. Split wide inventories into panels with repeated row IDs.

PAGE_HEADER = "FiLaby, 2025 \u00b7 pilot assessment"   # D-168
PDF_MARK = "\u2022"   # D-188: IBM Plex Serif has no \u25cf; the draft marker in the PDF is a bold red bullet
DRAFT_NOTE = "Draft for checking. The published version has no notes on reported figures."
DRAFT_LEGEND = (DRAFT_NOTE + " " + PDF_MARK + " Information that must exist is missing: correct the workbook; the note "
                "for each marker names the cell.")


class _Report:
    def __init__(self, styles, publication=True):
        self.styles = styles
        self.story = []
        self.notes = {}
        self.publication = publication

    def text(self, value, style="body"):
        html = _xml(value)
        if isinstance(value, dict):
            if value.get("runs"):
                parts = []
                for run in value["runs"]:
                    part = _xml(run.get("text"))
                    if run.get("style") in ("bold", "strong"):
                        part = "<b>" + part + "</b>"
                    elif run.get("style") in ("italic", "emphasis"):
                        part = "<i>" + part + "</i>"
                    parts.append(part)
                html = "".join(parts)
            if value.get("flag") and not self.publication:
                # D-186: marker for missing information students must correct
                html = f'<font color="#b3261e"><b>{PDF_MARK}</b></font> ' + html
            if value.get("reason") and not self.publication:
                key = value.get("trace_id") or json.dumps([value["reason"], value.get("causes")], sort_keys=True, default=str)
                if key not in self.notes:
                    self.notes[key] = (len(self.notes) + 1, value)
                index = self.notes[key][0]
                html += f' <super><link href="#note{index}" color="#563177">[{index}]</link></super>'
        return Paragraph(html, self.styles[style])

    def add(self, value, style="body"):
        if _text(value).strip() or isinstance(value, dict) and value.get("runs"):
            if style in ("heading", "caption"):
                # Reserve room for the first lines, including a split table row.
                # A KeepTogether heading would move an entire long table off page one.
                self.story.append(CondPageBreak(86 if style == "heading" else 60))
            self.story.append(self.text(value, style))

    def grid(self, rows, widths, heads=0, groups=(), spans=()):
        if not rows:
            return
        widths = [v / sum(widths) * WIDTH for v in widths]
        commands = [('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('LEFTPADDING', (0, 0), (-1, -1), 5), ('RIGHTPADDING', (0, 0), (-1, -1), 5),
                    ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                    ('LINEBELOW', (0, 0), (-1, -1), .35, RULE)]
        if heads:
            commands.append(('BACKGROUND', (0, 0), (-1, heads - 1), PALE))
        for row in groups:
            commands.append(('BACKGROUND', (0, row), (-1, row), PALE))
        commands.extend(('SPAN', (a, r), (b, r)) for r, a, b in spans if b > a)
        table = Table(rows, colWidths=widths, repeatRows=heads, splitInRow=1, hAlign="LEFT")
        table.setStyle(TableStyle(commands))
        self.story.extend([table, Spacer(1, 5)])

    def table(self, data):
        headers, rows = data.get("headers", []), data.get("rows", [])
        self.add(data.get("caption"), "caption")
        header_lines = data.get("header_rows") or ([headers] if headers else [])
        def expand(line):
            values, spans = [], []
            for value in line:
                count = int(value.get("colspan", 1)) if isinstance(value, dict) else 1
                spans.append((len(values), len(values) + count - 1))
                values.extend([value] + [""] * (count - 1))
            return values, spans
        expanded = [expand(line) for line in header_lines]
        n = max([len(v) for v, _ in expanded] + [len(row) for row in rows] + [0])
        if not n:
            return
        kinds, spans = data.get("row_kinds", []), data.get("spans", {})
        # For long inventories or many countries, repeat identity on each panel.
        # Project each span onto the selected columns so neither heading nor
        # shared value disappears when the column where it started lies outside.
        panels = [list(range(n))] if n <= 6 else [[0] + list(range(i, min(i + 4, n))) for i in range(1, n, 4)]
        for columns in panels:
            output, merged, groups = [], [], []
            def project(row, source_spans, header=False):
                values = [row[c] if c < len(row) else "" for c in columns]
                for left, right in source_spans:
                    visible = [i for i, c in enumerate(columns) if left <= c <= right]
                    if visible and right > left:
                        start, end = visible[0], visible[-1]
                        values[start] = row[left] if left < len(row) else ""
                        merged.append((len(output), start, end))
                        for i in range(start + 1, end + 1):
                            values[i] = ""
                output.append([self.text(v, "column" if header else "cell") for v in values])
            for values, colspans in expanded:
                project(values, colspans, True)
            for i, row in enumerate(rows):
                group = i < len(kinds) and kinds[i] == "group"
                source_spans = [(0, n - 1)] if group else [
                    (j, j + int(spans.get(f"{i},{j}", v.get("colspan", 1) if isinstance(v, dict) else 1)) - 1)
                    for j, v in enumerate(row)]
                if group:
                    groups.append(len(output))
                project(row, source_spans, group)
            weights = data.get("widths") or ([1.65] + [1] * (n - 1))
            if len(weights) != n or not all(isinstance(w, (float, int)) and w > 0 for w in weights):
                weights = [1] * n
            # Reserve enough space for a header such as "Group loan" even if
            # the typeset reference allocated its ID column only a few points.
            selected = [weights[i] for i in columns]
            minimum = sum(selected) * .075
            self.grid(output, [max(w, minimum) for w in selected], len(expanded), groups, merged)

    def chart(self, block):
        """Draw a chart block as a reportlab Drawing."""
        # D-178: Use chart_flowable from chart_pdf module
        try:
            from chart_pdf import chart_flowable
            drawing = chart_flowable(block)
            if drawing:
                self.story.append(drawing)
                self.story.append(Spacer(1, 10))
        except ImportError:
            # Fallback: print the text
            self.add(block.get('text'), 'body')

    def explain(self):
        # D-186: the published version has no notes on reported figures (they cite workbook cells)
        if not self.notes or self.publication:
            return
        self.story.append(CondPageBreak(100))
        self.add("Notes on reported figures", "heading")
        for index, value in self.notes.values():
            reason = _xml(_safe_note(value["reason"]))
            refs = []
            for cause in value.get("causes", []):
                parts = [cause.get("company"), cause.get("sheet"), cause.get("field"),
                         cause.get("position"), cause.get("year")]
                if cause.get("cell"):
                    parts.append(cause["cell"])
                label = " · ".join(str(x) for x in parts if x not in ("", None))
                if label and label not in refs:
                    refs.append(label)
            addresses = " / ".join(refs)
            detail = f' <font color="#514b57">{_xml(addresses)}</font>' if addresses else ""
            self.story.append(Paragraph(f'<a name="note{index}"/><b>[{index}]</b> {reason}{detail}',
                                        self.styles["footnote"]))


# 3. Print the headings, figures, scope, detailed sections and cited workbook
# rows supplied for this particular report. No dataset-specific copy is added.
def write_report_pdf(report_document, output, *, dataset=None, font_directory=None, publication=True):
    """Write a PDF to a path or writable binary stream from one web document.

    publication=False writes the draft for students and the course team: markers on missing information that must be
    corrected (D-186) and the notes on reported figures with their workbook cells."""
    with FONT_LOCK:
        styles = _styles(font_directory)
    page = _Report(styles, publication)
    import chart_pdf
    chart_pdf.set_fonts(styles["body"].fontName, styles["column"].fontName)   # D-188
    doc = report_document
    title = _text(doc.get("title") or doc.get("name") or "FiLaby report")
    page.add(title, "title")
    if not publication:
        page.add(DRAFT_LEGEND if doc.get("flags") else DRAFT_NOTE, "note")
    page.add(doc.get("specimen_warning"), "note")
    metrics = doc.get("metrics") or []
    if metrics:
        cells = []
        for m in metrics:
            trace = m.get("trace") or {}
            value = {**trace, "text": _text(m.get("value"))}
            items = [page.text(m["label"], "column"), page.text(value, "metric")]
            for extra in (m.get("qualifier"), m.get("detail")):
                if _text(extra):
                    items.append(page.text(extra, "cell"))
            cells.append(items)
        page.grid([cells], [1] * len(cells))
    intro = doc.get("intro_blocks") or doc.get("intro") or []
    if isinstance(intro, str):
        intro = [intro]
    sections = doc.get("sections", [])
    overview = doc.get("kind") == "overview"
    # D-175, D-179: "In short" stays one paragraph ("In short: the company ..."); the overview has no lead and no
    # "Scope and method": its take-aways stay in section 3 and its intro is printed as it is.
    lead = None if overview else next((p for p in list(intro) + [b for s in sections for b in s.get("blocks", [])]
                                       if re.match(r"^In short[:.]\s*", _text(p), re.I)), None)
    if lead is not None:
        page.add(lead)
    context = [p for p in intro if p is not lead]
    if context:
        if not overview:
            page.add("Scope and method", "heading")
        for p in context:
            page.add(p)
    # D-187: the supplements (tax amounts by position, workbook coverage) are check tables: draft only
    for section in list(sections) + ([] if publication else list(doc.get("supplements") or [])):
        page.add(section.get("heading"), "heading")
        blocks = section.get("blocks")
        if blocks is None:
            blocks = [*section.get("paragraphs", []), *[{"type":"table", "table":t} for t in section.get("tables", [])],
                      *[{"type":"note", "text":p} for p in section.get("notes", [])]]
        findings = [b for b in blocks if isinstance(b, dict) and b.get("type") == "finding"]
        if findings:   # D-179: key findings as cards, the figure large and the text below
            page.grid([[[page.text(b.get("figure", ""), "metric"), page.text(b.get("text", ""), "cell")]
                        for b in findings]], [1] * len(findings))
        for block in blocks:
            if block is lead:
                continue
            kind = block.get("type") if isinstance(block, dict) else "paragraph"
            if kind == "finding":
                continue
            if kind == "table":
                page.table(block["table"])
            elif kind == "chart":
                page.chart(block)
            else:
                page.add(block, "note" if kind == "note" else "body")
    page.explain()
    # D-183: the workbook sources stay in the workbooks; the PDF does not list them.
    destination = str(output) if isinstance(output, (str, os.PathLike)) else output
    pdf = SimpleDocTemplate(destination, pagesize=A4, leftMargin=42, rightMargin=42,
                            topMargin=46, bottomMargin=43, title=title, author="FiLaby",
                            invariant=1, pageCompression=1)
    def frame(canvas, document):
        canvas.saveState()
        canvas.setFillColor(PURPLE)
        canvas.setFont(styles["heading"].fontName, 10)
        canvas.drawString(48, A4[1] - 29, PAGE_HEADER)
        canvas.setStrokeColor(RULE)
        canvas.line(48, 34, A4[0] - 48, 34)
        canvas.setFont(styles["body"].fontName, 8.5)
        canvas.setFillColor(MUTED)
        canvas.drawRightString(A4[0] - 48, 20, str(document.page))
        canvas.restoreState()
    pdf.build(page.story, onFirstPage=frame, onLaterPages=frame)
