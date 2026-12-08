"""Calculate FiLaby reports directly from user-selected workbooks.

Inputs are paths to company and optional committee XLSX files, including virtual
paths in the browser. Output is one new folder with report.json, checker.json and
one PDF per report. 1. Prepare the same country and company results as the staff
CLI. 2. Validate and publish one complete local selection.
"""
import json
from pathlib import Path
import shutil
import uuid
from zipfile import BadZipFile

from company_document import company_document, slug
from country import read_committees, committee_checks, build_country, build_overview
from legacy_company import read_available_company


# 1. Keep each country's report, the overview, and the staff comparisons on a
# common set of companies. The CLI can also record incomplete cohort coverage.
def prepare_reports(paths, committee_paths, coverage, *, omit_invalid_companies=False,
                    statements=None, rates=None):
    # 2. Committee comparisons show which committee values differ from the
    # copies actually used for the cached Parameters in the company workbooks.
    errors = []
    if len({p.resolve() for p in paths}) != len(paths):
        errors.append("The same company workbook was supplied more than once.")
    committees = read_committees(committee_paths, publication=True)
    # Report order follows the named committees and companies in the workbooks.
    # Renaming files or reversing a browser selection must not reorder the
    # access-test references, country tables, notes, or links.
    committees["files"] = dict(sorted(committees["files"].items()))
    committees["access"].sort(key=lambda row: row["committee"])
    coverage["notes"].extend(committees["input_errors"])
    companies = []
    for path in paths:
        try:
            companies.append(read_available_company(path, committees))
        except (ValueError, BadZipFile, OSError) as exc:
            if omit_invalid_companies:
                coverage["omitted"].append(dict(name=path.name, reason=str(exc)))
            else:
                errors.append(f"{path.name}: {exc}")
    if not companies:
        errors.append("No usable company workbook was found in the selected folders.")
    companies.sort(key=lambda c:(c["country"].casefold(), c["name"].casefold()))
    coverage["included"] = [c["name"] for c in companies]
    for c in companies:
        if c.get("coverage_notes"):
            coverage["notes"].extend(f"{c['name']}: {note}" for note in c["coverage_notes"])
    if errors:
        raise ValueError("\n".join(errors))
    filenames = [slug(c["name"]) for c in companies]
    if not all(filenames) or len(set(filenames)) != len(filenames):
        raise ValueError("Company names must produce unique nonblank PDF filenames.")
    by_country = {}
    for c in companies:
        by_country.setdefault(c["country"], []).append(c)
    statements = {} if statements is None else statements
    if not isinstance(statements, dict) or set(statements) - {c["name"] for c in companies}:
        raise ValueError("Statements must be keyed by the exact company names in this batch.")
    countries = [build_country(by_country[k], committees, fx_rates=rates) for k in sorted(by_country)]
    overview = build_overview(countries, committees)["document"]
    documents, differences, committee_rows, review = {}, [], [], []
    def add_review(c, where, finding):
        review.append({"company": c["name"], "workbook": Path(c["path"]).name,
                       "location": where, "finding": finding})
    for c in companies:
        filename = f"company-{slug(c['name'])}.pdf"
        documents[filename] = company_document(c, statements.get(c["name"]))
        differences.extend({"company": c["name"], **r} for r in c["differences"])
        committee_rows.extend(committee_checks(c, committees))
        for warning in c["warnings"]:
            add_review(c, "Parameters / position review", warning)
        for r in c["values"]:
            # An explicitly searched-for, unreported amount is a distinct status.
            status = str(r.get("status") or "").strip()
            if not status and str(r.get("needed") or "").lower().startswith("no") and not r.get("warning"):
                continue
            checked = status.casefold().startswith("ok (checked")
            if not checked and status.casefold() != "not found" or r.get("warning"):
                add_review(c, f"Values row {r['row']}: {r['var']} {r['item'] or ''} {r['year']}",
                           ". ".join(str(x) for x in (status or "Required input has no status", r.get("warning")) if x))
    for k in countries:
        document = k["document"]
        document["links"] = [(f"company-{slug(c['name'])}.pdf", c["name"]) for c in k["companies"]]
        document["link_label"] = "Company documents:"
        documents[f"country-{slug(k['country'])}.pdf"] = document
    overview["link_label"] = "Country pages:"
    overview["links"] = [(f"country-{slug(k['country'])}.pdf", k["name"]) for k in countries]
    documents["overview.pdf"] = overview
    checks = dict(team=differences, committee=committee_rows, review=review)
    return documents, companies, countries, committees, checks


# 2. Validate the selected roles before calculating. Publish the directory only
# after the company reports, PDFs and citation-format results have all succeeded.
def run(companies, committees, output_dir, *, font_directory=None):
    """Write report.json, checker.json and pdf/<id>.pdf. The output must be new."""
    from citation_format import check_workbooks
    from web_reports import build_bundle, save_report_files
    from workbook_upload import validate_selected_paths

    paths, committee_paths = [Path(p) for p in companies], [Path(p) for p in committees]
    output = Path(output_dir)
    if output.exists():
        raise ValueError(f"{output} already exists. Choose a new output directory.")
    validate_selected_paths(paths, committee_paths)
    coverage = dict(included=[], omitted=[], notes=[])
    documents, companies, countries, committee_data, checks = prepare_reports(paths, committee_paths, coverage)
    bundle = build_bundle(documents, companies, countries, checks, coverage, False, committee_data)
    bundle["dataset"] = "custom"
    findings = check_workbooks(paths + committee_paths, "custom")
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = output.parent / (".filaby-" + uuid.uuid4().hex)
    stage.mkdir()
    try:
        # A browser package contains its own fonts. Native callers can point at
        # the same font files when building the example distributed with it.
        fonts = Path(font_directory) if font_directory is not None else Path(__file__).parent / "engine-fonts"
        save_report_files(stage, bundle, font_directory=fonts if font_directory is not None or fonts.is_dir() else None)
        (stage / "checker.json").write_text(json.dumps(findings, ensure_ascii=False, allow_nan=False),
                                            encoding="utf-8")
        stage.rename(output)
    finally:
        if stage.exists():
            shutil.rmtree(stage)

def structural_resources():
    """Return curriculum layout and row definitions to embed in an offline engine ZIP."""
    from legacy_company import _current_results
    from web_reference_layout import report_layout

    return {"engine-schema/report-layout.json": {kind:report_layout(kind) for kind in ("company","country","overview")},
            "engine-schema/result-rows.json": _current_results()}
