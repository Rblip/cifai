"""Build every generated file of the FiLaby site from one source: filaby/engine/.

    python tools/build_filaby.py            # rebuild engine.zip, report-data.js, checker-data.js, pdf/
    python tools/build_filaby.py --check    # rebuild into a temporary folder; fail if anything differs

Generated files (never edit them by hand):
    filaby/engine.zip         the engine sources, engine-fonts/ and engine-schema/ from filaby/engine/
    filaby/report-data.js     the Spain example (filaby/workbooks/*.xlsx), as the browser loads it
    filaby/checker-data.js    the checker's findings on the same workbooks
    filaby/pdf/*.pdf          one PDF per report of the Spain example

The build is deterministic: fixed ZIP timestamps, sorted entries, and ReportLab's invariant mode
(no creation date or random document ID in the PDFs). The check compares the ZIP's files and the
PDFs' decompressed contents, not their compressed bytes, which differ between zlib builds.
"""
import argparse
import filecmp
import json
import base64
import re
import zlib
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "filaby"
ENGINE = SITE / "engine"
WORKBOOKS = SITE / "workbooks"
ZIP_DATE = (2026, 1, 1, 0, 0, 0)


def engine_files(engine=ENGINE):
    """The files that make up the engine, as (path in the ZIP, path on disk), sorted."""
    files = []
    for path in sorted(engine.rglob("*")):
        rel = path.relative_to(engine)
        if path.is_dir() or "__pycache__" in rel.parts or path.suffix == ".pyc":
            continue
        top = rel.parts[0]
        if len(rel.parts) == 1 and path.suffix != ".py":
            continue
        if len(rel.parts) > 1 and top not in ("engine-fonts", "engine-schema"):
            continue
        files.append((rel.as_posix(), path))
    # Also include assets/filaby-charts.css for chart_html.style_tokens()
    site = engine.parent
    assets_css = site / "assets" / "filaby-charts.css"
    if assets_css.exists():
        files.append(("assets/filaby-charts.css", assets_css))
    return files


def build_engine_zip(target, engine=ENGINE):
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, path in engine_files(engine):
            info = zipfile.ZipInfo(name, ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, path.read_bytes())


def build_example(out_dir, engine=ENGINE, workbooks=WORKBOOKS):
    """Run the engine on the Spain example and write report-data.js, checker-data.js and pdf/."""
    import reportlab.rl_config
    reportlab.rl_config.invariant = 1
    sys.path.insert(0, str(engine))
    try:
        from pages_engine import prepare_reports
        from web_reports import build_bundle, save_report_files
        from citation_format import check_workbooks
        paths = sorted(workbooks.glob("*.xlsx"))
        coverage = dict(included=[], omitted=[], notes=[])
        documents, companies, countries, committees, checks = prepare_reports(paths, [], coverage)
        bundle = build_bundle(documents, companies, countries, checks, coverage, True, committees)
        out_dir.mkdir(parents=True, exist_ok=True)
        payload = save_report_files(out_dir, bundle, font_directory=engine / "engine-fonts")
        (out_dir / "report.json").unlink()
        (out_dir / "report-data.js").write_text("window.FILABY_REPORT = " + payload + ";\n", encoding="utf-8", newline="\n")
        findings = check_workbooks(paths, "example")
        (out_dir / "checker-data.js").write_text(
            "window.FILABY_CHECKER = " + json.dumps(findings, ensure_ascii=False, allow_nan=False) + ";\n",
            encoding="utf-8", newline="\n")
    finally:
        sys.path.remove(str(engine))


def build_all(site_dir):
    build_engine_zip(site_dir / "engine.zip")
    if (site_dir / "pdf").exists():
        shutil.rmtree(site_dir / "pdf")
    build_example(site_dir)


def pdf_content(data):
    """The decompressed content of every stream in a PDF, in order.

    Compressed bytes differ between zlib builds (Linux, macOS), and object offsets follow from them,
    so two PDFs with the same pages can differ byte for byte. Their stream contents do not.
    """
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        raw = m.group(1).strip()
        if raw.endswith(b"~>"):                      # ASCII85, then Flate
            try:
                raw = base64.a85decode(raw[:-2].replace(b"\n", b"").replace(b"\r", b""))
            except ValueError:
                pass
        try:
            out.append(zlib.decompressobj().decompress(raw))
        except zlib.error:
            out.append(raw)
    return out


def differences(built, site=SITE):
    """List the generated files in the site that differ from a fresh build in `built`."""
    out = []
    with zipfile.ZipFile(built / "engine.zip") as a, zipfile.ZipFile(site / "engine.zip") as b:
        names_a, names_b = set(a.namelist()), set(b.namelist())
        for n in sorted(names_a ^ names_b):
            out.append(f"engine.zip: {n} only in {'the fresh build' if n in names_a else 'the committed zip'}")
        for n in sorted(names_a & names_b):
            if a.read(n) != b.read(n):
                out.append(f"engine.zip: {n} differs from filaby/engine/{n}")
    for name in ("report-data.js", "checker-data.js"):
        if not filecmp.cmp(built / name, site / name, shallow=False):
            out.append(f"{name} differs from a fresh build")
    fresh = {p.name for p in (built / "pdf").glob("*.pdf")}
    committed = {p.name for p in (site / "pdf").glob("*.pdf")} if (site / "pdf").exists() else set()
    for n in sorted(fresh ^ committed):
        out.append(f"pdf/{n} only in {'the fresh build' if n in fresh else 'the committed site'}")
    for n in sorted(fresh & committed):
        if pdf_content((built / "pdf" / n).read_bytes()) != pdf_content((site / "pdf" / n).read_bytes()):
            out.append(f"pdf/{n} differs from a fresh build")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="compare with a fresh build; change nothing")
    args = parser.parse_args()
    if not args.check:
        build_all(SITE)
        print("Rebuilt filaby/engine.zip, report-data.js, checker-data.js and pdf/ from filaby/engine/.")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        built = Path(tmp)
        build_engine_zip(built / "engine.zip")
        build_example(built)
        diffs = differences(built)
    for d in diffs:
        print(d)
    if diffs:
        print("Generated files are out of date. Run: python tools/build_filaby.py")
        return 1
    print("Generated files match filaby/engine/.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
