"""Receive a local selection of FiLaby workbooks without modifying the originals.

Inputs are browser file names and base64-encoded XLSX bytes. Outputs are a local
directory of validated copies and a manifest of their names and roles.
1. Check selection and file names. 2. Verify each file's size and workbook role.
"""
import base64
import binascii
from io import BytesIO
from pathlib import Path, PureWindowsPath
import re
from zipfile import ZipFile

from openpyxl import load_workbook


MAX_FILE = 8 * 1024**2
MAX_TOTAL = 32 * 1024**2
MAX_REQUEST = ((MAX_TOTAL + 2) // 3) * 4 + 64000
COMPANY_SHEETS = {"Values", "Sources", "Entities", "Positions", "Parameters", "Our results", "Shared inputs"}
COMMITTEE_ROLES = {"Growth", "Lending", "Ownership"}


# 1. Every uploaded file must have its own portable basename. The display name
# is also used in the checker and in the source references in the generated report.
def _check_name(name, names):
    if (not isinstance(name, str) or not 1 <= len(name) <= 180 or name != name.strip()
            or name.startswith(("~$", ".")) or not name.lower().endswith(".xlsx")
            or re.search(r'[<>:"/\\|?*\x00-\x1f]',name) or PureWindowsPath(name).is_reserved()):
        raise ValueError("Choose an .xlsx file with a plain file name, without a folder or reserved characters.")
    if name.casefold() in names:
        raise ValueError(f"{name}: file names must be distinct across this upload.")
    names.add(name.casefold())


def upload_selection(data):
    if not isinstance(data, dict) or set(data) - {"companies", "committees"}:
        raise ValueError("Provide company workbooks and optional committee workbooks.")
    companies, committees = data.get("companies"), data.get("committees", [])
    if not isinstance(companies, list) or not 1 <= len(companies) <= 32:
        raise ValueError("Choose between 1 and 32 company workbooks.")
    if not isinstance(committees, list) or len(committees) > 3:
        raise ValueError("Choose at most one workbook for each of the three committees.")
    names = set()
    for entry in companies + committees:
        if not isinstance(entry, dict) or set(entry) != {"name", "data"}:
            raise ValueError("Every uploaded workbook needs a file name and its encoded contents.")
        name, contents = entry["name"], entry["data"]
        _check_name(name, names)
        if not isinstance(contents, str) or not contents or len(contents) > ((MAX_FILE + 2) // 3) * 4:
            raise ValueError(f"{name}: select a nonempty workbook of at most 8 MiB.")
    return {"companies": companies, "committees": committees}


# 2. Inspect the package and read just the workbook structure. The calculator
# handles individual missing financial inputs and submittable committee gaps.
def _validate_workbook(file, name, group, roles):
    try:
        with ZipFile(file) as xlsx:
            members = xlsx.infolist()
            if len(members)>2048 or sum(item.file_size for item in members)>96*1024**2:
                raise ValueError("the decompressed workbook exceeds the local import limit")
            if "xl/workbook.xml" not in xlsx.namelist():
                raise ValueError("the file does not contain an Excel workbook")
        book = load_workbook(file, read_only=True, data_only=True, keep_links=False)
        try:
            sheets = set(book.sheetnames)
            if group=="companies" and COMPANY_SHEETS <= sheets:
                for sheet in ("Values","Positions","Entities","Shared inputs","Parameters","Our results"):
                    rows, cols = book[sheet].max_row, book[sheet].max_column
                    if (rows is not None and rows<5) or (cols is not None and cols<2):
                        raise ValueError(f"{sheet} has no FiLaby field definitions")
        finally:
            book.close()
    except Exception as exc:
        raise ValueError(f"{name}: cannot read this XLSX workbook ({exc}).") from exc
    kinds = sheets & COMMITTEE_ROLES
    if group=="companies" and (kinds or not COMPANY_SHEETS <= sheets):
        raise ValueError(f"{name}: select a FiLaby company workbook under Company workbooks.")
    if group=="committees":
        if len(kinds)!=1 or COMPANY_SHEETS <= sheets:
            raise ValueError(f"{name}: select a Growth, Lending or Ownership workbook under Committee workbooks.")
        role = kinds.pop()
        if role in roles:
            raise ValueError(f"{name}: the selection contains more than one {role} committee workbook.")
        roles.add(role)


def save_workbooks(selection, directory):
    manifest = {"companies": [], "committees": []}
    roles = set()
    total_size = 0
    for group, entries in selection.items():
        for entry in entries:
            name = entry["name"]
            try:
                contents = base64.b64decode(entry["data"], validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError(f"{name}: workbook contents could not be decoded.") from exc
            total_size += len(contents)
            if not 0 < len(contents) <= MAX_FILE or total_size > MAX_TOTAL:
                raise ValueError("The selection exceeds 8 MiB per workbook or 32 MiB for all workbooks.")
            _validate_workbook(BytesIO(contents), name, group, roles)
            (directory / name).write_bytes(contents)
            manifest[group].append(name)
    return manifest



def validate_selected_paths(companies, committees):
    """Apply the upload checks to files already in a local or browser filesystem."""
    if not 1 <= len(companies) <= 32 or len(committees) > 3:
        raise ValueError("Choose 1 to 32 company workbooks and at most 3 committee workbooks.")
    roles, names = set(), set()
    total_size = 0
    for group, paths in (("companies", companies), ("committees", committees)):
        for path in paths:
            path = Path(path)
            _check_name(path.name, names)
            size = path.stat().st_size
            total_size += size
            if not 0 < size <= MAX_FILE or total_size > MAX_TOTAL:
                raise ValueError("The selection exceeds 8 MiB per workbook or 32 MiB for all workbooks.")
            _validate_workbook(path, path.name, group, roles)
