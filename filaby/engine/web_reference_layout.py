"""Read the published Spain TeX into the ordered blocks used by both local web cohorts.

The reference supplies headings, table geometry and page breaks. Only the teaching
fixture reads the reference wording and values. Other workbooks provide their own data.
"""
from functools import lru_cache
import json
from pathlib import Path
import re

PAGES = Path(__file__).resolve().parent / "filaby_min/sources/worked_example/spain_pages"


def plain(value):
    value = value.replace(r"\%", "%").replace(r"\&", "&").replace(r"\ ", " ")
    value = value.replace(r"\quad", " ").replace(r"\div", "÷").replace(r"\dots", "…")
    value = re.sub(r"\\(?:small|footnotesize|bfseries|large|textbf|emph)\b", "", value)
    value = re.sub(r"\\color\{gray\}|\\vspace\{[^}]*\}|\\par\b", "", value)
    value = value.replace("{,}", ",").replace("$", "").replace("{", "").replace("}", "")
    value = value.replace("~", " ").replace(chr(96)*2, "“").replace("''", "”")
    return " ".join(value.replace("---", "—").replace("--", "–").split())


def styled(source):
    text = plain(source)
    parts, offset = [], 0
    for match in re.finditer(r"\\(textbf|emph)\{((?:[^{}]|\{[^{}]*\})*)\}", source):
        phrase = plain(match[2])
        start = text.find(phrase, offset)
        if not phrase or start < 0:
            continue
        if start > offset:
            parts.append(dict(text=text[offset:start], style="plain"))
        parts.append(dict(text=phrase, style="bold" if match[1] == "textbf" else "italic"))
        offset = start + len(phrase)
    if not parts:
        return text
    if offset < len(text):
        parts.append(dict(text=text[offset:], style="plain"))
    return dict(text=text, runs=parts)


def text_of(value):
    return value["text"] if isinstance(value, dict) else value


def content_block(line):
    val = styled(line)
    is_note = r"\footnotesize" in line[:55]
    block = dict(val) if isinstance(val, dict) else dict(text=val)
    block["type"] = "note" if is_note else "paragraph"
    if block["text"].startswith("Terms used."):
        block["role"] = "glossary"
    return block


def table_cells(line):
    cells = []
    spans = {}
    for raw in re.split(r"(?<!\\)\s*&\s*", line[:-2]):
        raw = raw.strip()
        multi = re.fullmatch(r"\\multicolumn\{(\d+)\}\{(?:@\{\})?l\}\{(.*)\}", raw)
        if multi:
            n = int(multi[1])
            spans[len(cells)] = n
            cells.extend([styled(multi[2])] + [""] * (n - 1))
        else:
            cells.append(styled(raw))
    return cells, spans


def compact_header(cells, spans):
    header, index = [], 0
    while index < len(cells):
        span = spans.get(index, 1)
        cell = cells[index]
        if span > 1:
            cell = dict(cell) if isinstance(cell, dict) else dict(text=cell)
            cell["colspan"] = span
        header.append(cell)
        index += span
    return header


def table_widths(line, available_cm):
    cols = re.findall(r"L\{([\d.]+)cm\}|([XY])", line)
    fixed = sum(float(size) for size, flex in cols if size)
    # TeX adds tabcolsep padding on both sides of each interior column boundary.
    gap = 12 * 2.54 / 72.27
    flexible = (available_cm - fixed - max(0, len(cols)-1)*gap) / max(1, sum(bool(flex) for _, flex in cols))
    widths = [(float(size) if size else max(flexible,.5)) +
              gap * (0.5 if i in (0,len(cols)-1) else 1) for i,(size,flex) in enumerate(cols)]
    return [round(100*w/sum(widths),4) for w in widths]


def teaching_document(source):
    sections, intro = [], []
    title, caption, specimen = "", "", ""
    table, head_rows = None, []
    header_done, new_page = False, False
    margin = re.search(r"newgeometry\{margin=([\d.]+)cm", source)
    available = 21 - 2*float(margin[1]) if margin else 18.6
    for raw in source.splitlines():
        line = raw.strip()
        if not line or line.startswith("%"):
            continue
        if line.startswith(r"\begin{tabularx}"):
            table = dict(caption=caption, headers=[], rows=[], row_kinds=[], spans={},
                         widths=table_widths(line, available))
            caption, head_rows, header_done = "", [], False
            continue
        if table is not None:
            if line.startswith(r"\end{tabularx}"):
                if len(head_rows) > 1:
                    table["header_rows"] = head_rows
                sections[-1]["blocks"].append(dict(type="table", table=table))
                table = None
            elif line == r"\midrule":
                header_done = True
            elif line.endswith(r"\\"):
                row, spans = table_cells(line)
                if not header_done:
                    head_rows.append(compact_header(row, spans))
                    if not table["headers"]:
                        table["headers"] = [text_of(c) for c in row]
                    if len(head_rows) == 2:
                        label = ""
                        for i,c in enumerate(row):
                            label = table["headers"][i] or label
                            table["headers"][i] = " · ".join(filter(None,[label,text_of(c)]))
                else:
                    idx = len(table["rows"])
                    for i,n in spans.items():
                        table["spans"][f"{idx},{i}"] = n
                    table["rows"].append(row)
                    group = (spans.get(0)==len(row) or
                             (len(row)>1 and r"\textbf" in line and not any(text_of(c) for c in row[1:])))
                    table["row_kinds"].append("group" if group else "")
            continue
        if "WORKED EXAMPLE." in line and not title:
            specimen = plain(line)
            continue
        if line.startswith(r"{\large\bfseries"):
            title = plain(line)
            continue
        if line in (r"\newpage", r"\cpbreak"):
            new_page = True
            continue
        if not title or line in (r"\vfill", r"\end{document}", r"{\footnotesize"):
            continue
        if re.match(r"\\textbf\{(?:[1-4]|Appendix)\\quad ", line):
            sections.append(dict(heading=plain(line), blocks=[], new_page=new_page))
            new_page = False
        elif line.startswith(r"\textbf{\footnotesize "):
            caption = plain(line)
        else:
            block = content_block(line)
            if block["text"]:
                (sections[-1]["blocks"] if sections else intro).append(block)
    if not title or not sections or table is not None:
        raise ValueError("Incomplete published teaching template.")
    for s in sections:
        s["tables"] = [b["table"] for b in s["blocks"] if b["type"] == "table"]
        s["paragraphs"] = [b["text"] for b in s["blocks"] if b["type"] == "paragraph"]
        s["notes"] = [b["text"] for b in s["blocks"] if b["type"] == "note"]
    return dict(title=title, specimen_warning=specimen, intro=[b["text"] for b in intro],
                intro_blocks=intro, sections=sections)


@lru_cache(maxsize=3)
def reference(kind):
    file = {"company": "ExampleSA_company_document.tex", "country":"Spain_country_page.tex",
            "overview":"Overview_worked_example.tex"}[kind]
    source = (PAGES / file).read_text(encoding="utf-8")
    if kind == "country":
        source = source.replace(r"\input{spain_page_body.tex}", (PAGES / "spain_page_body.tex").read_text(encoding="utf-8"))
    return teaching_document(source)


@lru_cache(maxsize=3)
def report_layout(kind):
    """Use only the shapes, styling and general explanations needed for live reports."""
    resource = Path(__file__).parent / "engine-schema" / "report-layout.json"
    if resource.is_file():
        return json.loads(resource.read_text(encoding="utf-8"))[kind]
    source = reference(kind)["sections"]
    sections = []
    for model in source:
        tables = []
        for original in model["tables"]:
            starts = {}
            for i, row in enumerate(original["rows"]):
                cell = row[0]
                if isinstance(cell,dict) and cell.get("runs"):
                    starts[str(i)] = cell["runs"][0]
            tables.append({"widths":original["widths"], "row_kinds":original["row_kinds"],
                           "spans":original["spans"], "styled_starts":starts})
        sections.append({"new_page":model["new_page"], "tables":tables})
    layout = {"sections":sections}
    if kind == "company":
        layout["growth_note"] = source[0]["blocks"][1]
        layout["stake_method"] = source[1]["blocks"][0]["text"]
        layout["glossary"] = source[-1]["blocks"][-1]
    return layout


def apply_layout(page, kind):
    """Use the published section breaks and column widths on every live cohort."""
    canonical = report_layout(kind)
    # D-176: Country reports may have an optional "The break-even stake" section
    # Allow for 3 or 4 sections for country reports
    if kind == "country" and len(page["sections"]) not in (3, 4):
        raise ValueError(f"{page['title']}: unexpected number of sections for {kind} report")
    elif kind != "country" and len(page["sections"]) != len(canonical["sections"]):
        raise ValueError(f"{page['title']}: unexpected number of sections for {kind} report")
    # Match sections by index; if page has 4 sections and canonical has 3,
    # the extra section (chart) should be at index 1
    if kind == "country" and len(page["sections"]) == 4:
        # Insert the chart section model (empty) at position 1
        models = [canonical["sections"][0], {"new_page": False, "tables": []}, 
                  canonical["sections"][1], canonical["sections"][2]]
    else:
        models = canonical["sections"]
    for section, model in zip(page["sections"], models):
        section["new_page"] = model["new_page"]
        tables = [block["table"] for block in section["blocks"] if block["type"]=="table"]
        section["tables"] = tables
        section["notes"] = [b["text"] for b in section["blocks"] if b["type"]=="note"]
        section["paragraphs"] = [b["text"] for b in section["blocks"] if b["type"]=="paragraph"]
        for table in tables:
            # The company appendix can also contain a smaller-positions table with
            # the same column roles as the main-positions table.
            matches = [t for t in model["tables"] if len(t["widths"])==len(table["headers"])]
            if not matches and kind=="company":
                matches = [t for s in canonical["sections"] for t in s["tables"]
                           if len(t["widths"])==len(table["headers"])]
            if matches:
                if "widths" not in table:
                    table["widths"] = matches[0]["widths"]
                if "spans" not in table and len(table["rows"])==len(matches[0]["row_kinds"]):
                    table["spans"] = matches[0]["spans"].copy()
                if "row_kinds" not in table and len(table["rows"])==len(matches[0]["row_kinds"]):
                    table["row_kinds"] = list(matches[0]["row_kinds"])
    return page
