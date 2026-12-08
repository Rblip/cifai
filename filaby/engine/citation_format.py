"""Check citation formatting in submitted FiLaby company and committee workbooks.

Input: explicit local workbook paths. Output: plain JSON-compatible workbook counts
and one finding per field that requires correction. No PDF, website or model is read.
1. Inspect cited company entries and their source register. 2. Follow the separate
source-column rules in committee templates. 3. Count complete and flagged rows.
"""
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
import math
import re

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter


COUNTS = ("checked_rows", "complete_rows", "flagged_rows", "issues", "not_found_rows",
          "not_applicable_rows", "skipped_rows")
PDF_TYPES = {"AR", "FS", "ANN", "CPA", "GRP", "CBCR"}
NA = {"n/a", "n.a.", "not applicable", "not_applicable"}


def _text(x):
    return "" if x is None else str(x).strip()


def _has(x):
    return bool(_text(x))


def _number(x):
    return isinstance(x, (int, float, Decimal)) and not isinstance(x,bool) and math.isfinite(x)


def _contains_number(quote, value):
    """Match a complete number, accommodating decimal and grouping punctuation.

    Only the workbook's requested statement that the quote contains the number
    is tested. This does not assign that number to a year, entity or position.
    """
    goal = abs(Decimal(str(value)))
    if goal == 0 and re.search(r"(?:^|\s)[—–−](?:\s|$)", quote):
        return True
    # Spaces only group three digits. Other spaces separate adjoining table cells.
    text = quote.replace("\u00a0"," ").replace("\u202f"," ")
    pattern = r"(?<![\w\d])(?:\d{1,3}(?:[ '\u2019]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*)(?!\d)"
    for token in re.findall(pattern,text):
        core=re.sub(r"[ '\u2019]","",token)
        candidates = set()
        if core.isdigit():
            candidates.add(core)
        elif "," in core and "." in core:
            # The rightmost separator is decimal. All preceding groups must
            # have three digits; "12,34.5" is not a valid rendering of 1234.5.
            decimal_mark, group_mark = (".",",") if core.rfind(".")>core.rfind(",") else (",",".")
            if re.fullmatch(r"\d{1,3}(?:"+re.escape(group_mark)+r"\d{3})+"+re.escape(decimal_mark)+r"\d+",core):
                candidates.add(core.replace(group_mark,"").replace(decimal_mark,"."))
        else:
            if len(re.findall(r"[.,]",core))==1:
                candidates.add(core.replace(",","."))
            if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+",core):
                candidates.add(re.sub(r"[.,]","",core))
        for candidate in candidates:
            if re.fullmatch(r"\d+(?:\.\d+)?",candidate) and Decimal(candidate)==goal:
                return True
    # Adjacent table cells such as "1 000" could also be separate values. No
    # punctuation parser can identify the intended table column from the quote.
    return any(Decimal(t)==goal for t in re.findall(r"(?<![\w.,\d])\d+(?![.,\d])",text))


class _Book:
    def __init__(self,path,company,version):
        self.info = dict(workbook=path.name,company=company,version=version,
                         **dict.fromkeys(COUNTS,0))
        self.issues = []

    def check(self,sheet,row,field,issues,doc="",page=None,not_found=False):
        self.info["checked_rows"]+=1
        self.info["not_found_rows"]+=int(not_found)
        self.info["flagged_rows" if issues else "complete_rows"]+=1
        self.info["issues"]+=len(issues)
        for col,code,message in issues:
            self.issues.append(dict(workbook=self.info["workbook"],company=self.info["company"],
                                    version=self.info["version"],sheet=sheet,row=row,
                                    cell=f"{get_column_letter(col)}{row}",field=field,doc_id=_text(doc),
                                    page=page if isinstance(page,(int,float,str)) else _text(page),
                                    issue=message,code=code))

    def skip(self,na=False):
        self.info["not_applicable_rows" if na else "skipped_rows"]+=1


def _company(wb,path):
    def matrix(sheet,width=26):
        if sheet not in wb:
            return []
        return [tuple(row)+(None,)*max(0,width-len(row)) for row in wb[sheet].values]
    values=matrix("Values")
    register=matrix("Sources")
    header=_text(values[0][0]) if values else ""
    match=re.search(r"\bv(\d+(?:\.\d+)+)",header,re.I)
    company=_text(values[2][1]) if len(values)>2 else ""
    if not company:
        issuers={_text(r[1]) for r in register[5:] if _text(r[2]).upper() in ("AR","FS")
                 and _text(r[3])=="2025" and _has(r[1])}
        if len(issuers)==1:
            company=issuers.pop()
    book=_Book(path,company or path.stem,match[1] if match else "")
    book.info.update(kind="company",scope="Values, Entities, Sources and, when present in the submitted version, Terms and Tax paid.")
    ids=defaultdict(list)
    for i,r in enumerate(register[5:],6):
        if _has(r[0]):
            ids[_text(r[0]).casefold()].append(i)
    for i,r in enumerate(register[5:],6):
        if not any(_has(v) for v in r[:6]):
            continue
        issues=[];doc=_text(r[0]);typ=_text(r[2]).upper()
        if not doc:
            issues.append((1,"missing_source_id","Enter the document ID for this source-register entry."))
        elif len(ids[doc.casefold()])>1:
            issues.append((1,"duplicate_source_id",f"Document ID also occurs in Sources rows {', '.join(map(str,ids[doc.casefold()]))}."))
        elif doc.lower().endswith(".pdf") or re.search(r"[\\/]",doc):
            issues.append((1,"source_id_not_stem","Use the PDF file name without the folder or .pdf extension."))
        if typ not in PDF_TYPES:
            issues.append((3,"invalid_document_type","Enter one of the source types AR, FS, ANN, CPA, GRP or CBCR."))
        book.check("Sources",i,"source register",issues,doc)
    def cite(sheet,i,field,r,cols,search_col,number_in_quote=False,quote_bounds=True,selection=()):
        val_col,doc_col,page_col,quote_col=cols
        value,doc,page,quote=(r[col-1] for col in cols)
        doc=_text(doc);quoted=_text(quote);marker=_text(value).casefold()
        if marker in NA:
            book.skip(True);return
        if not any(_has(v) for v in (value,doc,page,quote)):
            book.skip();return
        issues=list(selection)
        if marker=="not_found":
            if not _has(r[search_col-1]):
                issues.append((search_col,"missing_search_note","Name the documents searched, or identify the position carrying joint interest."))
            book.check(sheet,i,field,issues,doc,page,not_found=True)
            return
        if not _has(value):
            issues.append((val_col,"citation_without_entry","This row has a citation but no value or text claim. Complete or remove the partial entry."))
        if not doc:
            issues.append((doc_col,"missing_doc_id","Enter the document ID used in Sources."))
        else:
            matches=ids.get(doc.casefold(),[])
            if not matches:
                issues.append((doc_col,"unregistered_doc_id","This document ID has no matching row in Sources."))
            elif len(matches)>1:
                issues.append((doc_col,"ambiguous_doc_id",f"This document ID matches Sources rows {', '.join(map(str,matches))}."))
        if not _has(page):
            issues.append((page_col,"missing_pdf_page","Enter the physical page number of the cited PDF."))
        elif not (_number(page) and page>=1 and int(page)==page):
            issues.append((page_col,"invalid_pdf_page","Enter one positive whole PDF page number in a numeric cell."))
        if not quoted:
            issues.append((quote_col,"missing_quote","Enter the quotation supporting this recorded entry."))
        elif quote_bounds and not 5<=len(quoted)<=200:
            issues.append((quote_col,"quote_length","Enter a quotation between 5 and 200 characters."))
        elif number_in_quote and _number(value) and not _contains_number(quoted,value):
            issues.append((quote_col,"number_not_in_quote","The quote does not contain the entered number as printed. For a derived figure document its cited components and calculation."))
        book.check(sheet,i,field,issues,doc,page)

    pos={_text(r[0]):r for r in matrix("Positions")[5:11] if _has(r[1]) and _has(r[3])}
    loans=any(_text(r[3]).casefold()=="owed to the group" for r in pos.values())
    selected_rows=defaultdict(list)
    for i,r in enumerate(values[5:],6):
        if _has(r[6]) and _text(r[17]).upper()=="Y" and _has(r[11]):
            selected_rows[tuple(_text(v).casefold() for v in r[6:9])].append(i)
    for i,r in enumerate(values[5:],6):
        if not _has(r[6]):
            continue
        field=" / ".join(_text(x) for x in r[6:9] if _has(x))
        needed=_text(r[2]).casefold()
        if needed.startswith(("no:","later:")) or (
                _text(r[7]).startswith("P") and r[7] not in pos) or (
                r[7]=="C1" and not loans):
            book.skip(True);continue
        if _text(r[17]).upper()!="Y":
            book.skip();continue
        duplicates=selected_rows.get(tuple(_text(v).casefold() for v in r[6:9]),[])
        selection=[]
        if i in duplicates and len(duplicates)>1:
            selection=[(18,"multiple_selected_sources",f"Rows {', '.join(map(str,duplicates))} select more than one source for this variable, position and year. Mark exactly one row Y.")]
        cite("Values",i,field,r,(12,14,15,17),19,number_in_quote=True,selection=selection)
    for i,r in enumerate(matrix("Entities")[5:19],6):
        if 6<=i<=12:
            if i>=10 and not loans:
                book.skip(True);continue
            cite("Entities",i,_text(r[0]),r,(2,3,4,5),6,quote_bounds=False)
        elif 16<=i<=19:
            cite("Entities",i,f"Funding purpose / {_text(r[0])}",r,(2,3,4,5),7,quote_bounds=False)
    for i,r in enumerate(matrix("Terms")[5:29],6):
        if r[0] not in pos or _text(r[3]).lower().startswith("no:"):
            book.skip(True);continue
        cite("Terms",i,f"{r[0]} / {r[1]}",r,(8,9,10,11),13)
    taxes=matrix("Tax paid")
    if len(taxes)>=6:
        cite("Tax paid",6,"2025 domestic current income tax",taxes[5],(6,8,9,10),12)
    return book


def _committee(wb,path,role):
    book=_Book(path,role+" committee","")
    book.info.update(kind="committee",
        scope="Checks the attribution columns for entered committee values, registers, legal provisions and disagreements. The access-test log and conventions have no formal citation columns.")
    headers=None
    for i,raw in enumerate(wb[role].values,1):
        r=tuple(raw)+(None,)*max(0,14-len(raw))
        key=_text(r[0]).casefold()
        if key in ("input","country code") and _text(r[4]).startswith("source") or key in (
                "register","note","country (code)","borrower's country") or (
                key=="firm" and _text(r[1]).casefold() in ("beta","seat")):
            headers=[_text(v).casefold() for v in r]
            continue
        if not any(_has(v) for v in r) or (not any(_has(v) for v in r[1:]) and not key.startswith("risk-free")):
            headers=None
            continue
        if not headers or not key:
            continue
        tag=headers[0];needs=[]; locator=None
        if key.startswith("market risk premium (as in the course: 0.06 unless") and r[2]==.06:
            # The row itself states the course's source and fixed default.
            # The committee must document a reason only when it chooses a different rate.
            book.check(role,i,_text(r[0]),[])
            continue
        if tag in ("input","country code") or (tag=="firm" and headers[1]=="seat"):
            if not _has(r[2]):
                book.skip();continue
            needs=[(5,"source document or official site"),(7,"quote or series code"),(8,"retrieval date")]
            locator=6
        elif tag=="firm" and headers[1]=="beta":
            if _has(r[1]):needs.append((9,"source of beta series"))
            if _has(r[3]):needs.append((8,"source of share price"))
        elif tag=="register" and any(_has(v) for v in r[2:9]):
            needs=[(4,"register web address"),(8,"how to cite this register")]
        elif tag=="note" and _has(r[1]):
            needs=[(3,"sources cited in this country note")]
        elif tag=="country (code)" and _has(r[1]):
            needs=[(3,"legal provision for the publication requirement")]
        elif tag=="borrower's country" and any(_has(v) for v in r[2:4]):
            needs=[(6,"source (provision, document or page)")]
        if not needs:
            book.skip();continue
        issues=[(col,"missing_committee_source_field","Enter the "+label+".") for col,label in needs if not _has(r[col-1])]
        # Official series identifiers can serve as locators. A paragraph of prose
        # without a table, page or series identifier is not itself a locator.
        if locator and not _has(r[locator-1]) and not re.search(r"\bseries\s*(?:code|id)\b|\b[A-Z][A-Z0-9_]*(?:[._:-][A-Z0-9_]+)+\b|^[A-Z]{2,}[A-Z0-9]*\d[A-Z0-9]*$",_text(r[6])):
            issues.append((locator,"missing_committee_locator","Enter a page or table, or identify the official series code."))
        if locator and _has(r[7]) and not isinstance(r[7],date):
            date_text=_text(r[7])
            for layout in ("%Y-%m-%d","%d.%m.%Y","%d/%m/%Y","%m/%d/%Y","%d %b %Y","%d %B %Y"):
                try:
                    datetime.strptime(date_text,layout)
                    break
                except ValueError:
                    pass
            else:
                issues.append((8,"invalid_retrieval_date","Enter a valid calendar date for retrieval."))
        if tag=="register" and _has(r[3]) and not re.search(r"(?:https?://|www\.)[^\s]+|[a-z0-9-]+\.[a-z]{2,}(?:/|$)",_text(r[3]),re.I):
            issues.append((4,"invalid_register_address","Enter the register's web address."))
        book.check(role,i,_text(r[0]),issues)
    if "Disagreements" in wb:
        for i,raw in enumerate(wb["Disagreements"].values,1):
            if i<5:continue
            r=tuple(raw)+(None,)*max(0,8-len(raw))
            if not _has(r[4]):continue
            issues=[] if _has(r[5]) else [(6,"missing_dispute_source","Enter the source for the team’s proposed value.")]
            book.check("Disagreements",i,_text(r[3]) or "proposed value",issues)
    return book


def check_workbooks(paths, dataset):
    """Return one deterministic report for the explicitly supplied XLSX files."""
    checks=[]
    for path in sorted({Path(p) for p in paths},key=lambda p:(p.name.casefold(),str(p))):
        wb=load_workbook(path,read_only=True,data_only=True)
        try:
            if {"Values","Entities","Sources","Positions"} <= set(wb.sheetnames):
                result=_company(wb,path)
            else:
                role=next((x for x in ("Growth","Lending","Ownership") if x in wb.sheetnames),None)
                if not role:
                    raise ValueError(f"{path.name}: unsupported FiLaby workbook layout")
                result=_committee(wb,path,role)
            checks.append(result)
        finally:
            wb.close()
    checks.sort(key=lambda check:(check.info["kind"]=="committee", check.info["company"].casefold()))
    books=[check.info for check in checks]
    findings=[issue for check in checks for issue in check.issues]
    totals={key:sum(b[key] for b in books) for key in COUNTS}
    return dict(dataset=dataset,summary=dict(workbooks=len(books),**totals),workbooks=books,rows=findings,
                scope="Checks the format of citation fields in the included company and committee workbooks. Empty, unstarted citation rows are skipped.")

