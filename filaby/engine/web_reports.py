"""Turn the calculator’s workbook results into local web reports.

Inputs are company and country results, committee inputs and workbook checks.
Output is a self-contained HTML directory, readable offline.
1. Build the company, country and overview sections from workbook results.
2. Assemble metrics, workbook evidence and links for each report.
3. Save the structured results, local interface assets and corrected example workbook.
"""
import json
from pathlib import Path
import re
import shutil

from company_document import fmt, rank_positions, slug
from web_company_template import company_web_document
from web_country_template import country_page, overview_page
from web_reference_layout import apply_layout
from web_missing import annotate_missing

HERE = Path(__file__).resolve().parent


# 2. Expose only the evidence needed to trace financial inputs. Raw Team sheets
# and student identities never enter the exported document or its asset bundle.
def evidence(company):
    register = {v["doc_id"]: v for v in company["sources"]}
    result = []
    def add(sheet, record, field, item="", year=None, unit="", row=None):
        value = record.get("printed", record.get("value"))
        if value is None and not record.get("doc_id") and not record.get("quote"):
            return
        doc = record.get("doc_id")
        actual_sheet = record.get("sheet", sheet)
        original_row = record.get("row", row)
        # Values column U is the workbook's own review field. Readers see
        # the source here and the calculator's findings on the Checks page.
        source = dict(sheet=actual_sheet, row=original_row, field=field, item=item, year=year,
                      value=value, unit=unit, document=doc, page=record.get("page"),
                      quote=record.get("quote"), issuer=register.get(doc, {}).get("issuer"), note=record.get("note"))
        if actual_sheet == "Values" and isinstance(value, (int, float)) and record.get("value") is None:
            source["calculation"] = "Submitted amount excluded from the calculation"
        result.append(source)
    for v in company["values"]:
        scale = v.get("scale")
        unit = (company["currency"] + " " + str(scale)).strip() if v.get("unit") == "amount" and scale else scale or v.get("unit") or ""
        add("Values", v, v.get("label") or v["var"], v.get("item"), v.get("year"), unit)
    for field, entry in company["entities"].items():
        add("Entities", entry, field)
    for year, entry in company["purposes"].items():
        add("Entities", entry, "Stated purpose of funding", year=year)
    for position in company["positions"]:
        for field, entry in position["terms"].items():
            add("Terms", entry, field.replace("_", " "), position["id"])
    tax = company["tax_paid_source"]
    add(tax.get("sheet", "Tax paid"), tax, "Domestic current income tax", year=2025,
        unit=company["currency"] + " thousands", row=tax.get("row", 6))
    return result



def position_tax_table(company):
    # Report the amounts already calculated for each bilateral position. This lets
    # readers see a supported loan or deposit even if another position has no rate.
    _, _, labels = rank_positions(company["positions"])
    rows = []
    # D-160: Only include positions that have labels (i.e., exist at end of 2025)
    for p in company["positions"]:
        if p["id"] not in labels:
            continue
        loan = p["direction"] == "loan"
        amounts = [p.get("interest"), p.get("tax_home"), p.get("tax_counterparty")]
        rows.append([labels[p["id"]], p["name"], p["country"] or "country not stated",
                     "Loan" if loan else "Deposit",
                     *[fmt(v, 3, .001, True) for v in amounts]])
    return {"caption": "Estimated annual effects, " + company["currency"] + " million",
            "headers": ["ID", "Group counterparty", "Country", "Position", "Interest",
                        "Company tax saved on loans or incurred on deposits",
                        "Counterparty tax incurred on loans or saved on deposits"], "rows": rows}



_SKIP = {"name", "id", "title", "company", "causes", "pdf", "pdf_publication", "workbook", "evidence", "links", "kind",
         "country", "currency", "flag", "flags", "trace_id", "refs", "missing_contributions"}


def short_name(name):
    """Drop leading abbreviations (\"Dr. Ing. h.c. F. Porsche AG\" -> \"Porsche AG\"); keep at least two words."""
    words = str(name).split()
    while len(words) > 2 and words[0].endswith("."):
        words.pop(0)
    return " ".join(words)


def short_names(documents, names):
    pairs = [(n, short_name(n)) for n in names if short_name(n) != n]
    for doc in documents:
        seen = set()

        def fix(text):
            for full, short in pairs:
                start = 0
                while True:
                    i = text.find(full, start)
                    if i < 0:
                        break
                    if full in seen:
                        text = text[:i] + short + text[i + len(full):]
                        start = i + len(short)
                    else:
                        seen.add(full)
                        rest = text[i + len(full):]
                        add = "" if rest.startswith(f" ({short})") else f" ({short})"
                        text = text[:i + len(full)] + add + rest
                        start = i + len(full) + len(add)
            return text

        def walk(v):
            if isinstance(v, dict):
                for k in list(v):
                    if k in _SKIP:
                        continue
                    if isinstance(v[k], str):
                        v[k] = fix(v[k])
                    else:
                        walk(v[k])
            elif isinstance(v, list):
                for i, x in enumerate(v):
                    if isinstance(x, str):
                        v[i] = fix(x)
                    else:
                        walk(x)
        for key in ("intro", "metrics", "sections", "supplements"):
            walk(doc.get(key))


def build_bundle(documents, companies, countries, checks, coverage, example, committees):
    report = dict(dataset="example" if example else "teams", year=2025,
                  documents=[], checks=checks, coverage=coverage)
    available = {f"company-{slug(c['name'])}": c for c in companies}
    geographic = {f"country-{slug(c['country'])}": c for c in countries}
    for filename, doc in documents.items():
        key = Path(filename).stem
        kind = key.split("-")[0]
        if key in available:
            page = company_web_document(available[key], doc)
        elif key in geographic:
            page = country_page(geographic[key])
        else:
            page = overview_page(countries, doc)
        apply_layout(page, kind)
        if isinstance(page["intro"], str):
            page["intro"] = [page["intro"]]
        page.update(id=key, kind=kind, links=[dict(id=Path(path).stem, label=label)
                    for path, label in doc.get("links", [])], evidence=[])
        if key in available:
            c = available[key]
            # Detailed diagnostics stay outside the published Spain page structure.
            supplements = []
            if c["positions"]:
                supplements.append(dict(heading="Tax amounts by position", tables=[position_tax_table(c)]))
            if c.get("coverage_notes"):
                supplements.append(dict(heading="Coverage of this workbook", paragraphs=c["coverage_notes"]))
            page["supplements"] = supplements
            page.update(name=c["name"], country=c["country"], currency=c["currency"],
                        evidence=evidence(c), workbook=Path(c["path"]).name)
        elif key in geographic:
            c = geographic[key]
            page.update(name=c["name"], country=c["country"], currency=c["currency"])
        else:
            page.update(name="Overview", country="", currency="")
            page["metrics"] = []          # D-179: no header cards on the overview
        report["documents"].append(page)
    from workbook_input_checks import check_workbooks
    inputs = [c["path"] for c in companies] + list(committees["files"].values())
    report["input_issues"] = check_workbooks(inputs, report["dataset"])
    report["missing"] = annotate_missing(report["documents"], companies, committees)
    # D-189: full legal name at the first mention on a page, the short name in brackets, then the short name
    short_names(report["documents"], [c["name"] for c in companies])
    # D-186: markers for missing information students must correct (shown in the draft version only)
    from markers import mark_documents
    mark_documents(report["documents"], companies)
    return report


# 3. Every asset, including font files and the download, travels with this local export.
def export_web(directory, bundle, companies):
    # The report's source IDs, pages and quotes come from the workbooks themselves.
    for filename in ("index.html", "style.css", "app.js"):
        shutil.copyfile(HERE / "web" / filename, directory / filename)
    shutil.copytree(HERE / "desktop-assets", directory / "assets")
    payload = save_report_files(directory, bundle)
    (directory / "report-data.js").write_text("window.FILABY_REPORT = " + payload + ";\n", encoding="utf-8")
    (directory / "checker-data.js").write_text("window.FILABY_CHECKER = null;\n", encoding="utf-8")


def save_report_files(directory, bundle, *, font_directory=None):
    """Save selectable PDFs and the structured report shared by both interfaces."""
    from web_pdf import write_report_pdf
    pdf_folder = directory / "pdf"
    pdf_folder.mkdir(exist_ok=True)
    for document in bundle["documents"]:
        identifier = document["id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", identifier):
            raise ValueError(f"Invalid report identifier: {identifier!r}")
        # D-186: the example is published as is; teams get a draft (markers and notes) and a published version
        if bundle.get("dataset") == "example":
            document["pdf"] = f"pdf/{identifier}.pdf"
            write_report_pdf(document, pdf_folder / f"{identifier}.pdf", font_directory=font_directory,
                             publication=True)
        else:
            document["pdf"] = f"pdf/{identifier}.pdf"
            document["pdf_publication"] = f"pdf/{identifier}-publication.pdf"
            write_report_pdf(document, pdf_folder / f"{identifier}.pdf", font_directory=font_directory,
                             publication=False)
            write_report_pdf(document, pdf_folder / f"{identifier}-publication.pdf", font_directory=font_directory,
                             publication=True)
    payload = json.dumps(bundle, ensure_ascii=False, allow_nan=False, default=str)
    (directory / "report.json").write_text(payload, encoding="utf-8")
    return payload
