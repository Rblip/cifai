"""Check the format and presence of inputs that a submitted FiLaby workbook asks for.

Inputs: company and committee XLSX files, read without changing their values or formulas.
Output: one finding per affected input cell. A valid zero is an entered number.
1. Determine which positions, accounting alternatives and years require company inputs.
2. Check numeric committee inputs and started access-test rows.
3. Return counts and cell addresses for the selected workbooks.
"""
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
import re

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from citation_format import NA, _has, _number, _text
from country import committee_inputs, firm_match, read_committees


SCALES = ("units", "k", "m", "bn")
DIRECTIONS = ("owed to the group", "owed by the group")
COUNTRY = re.compile(r"[A-Z]{2}")
DECIMAL = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")
NONNEGATIVE_RATES = {"tau_B", "tau_I", "min_tax", "limit_ratio"}


def matrix(book, sheet, columns, first=1, last=None):
    if sheet not in book:
        return []
    source = book[sheet]
    source.reset_dimensions()
    return list(source.iter_rows(min_row=first, max_row=last, max_col=columns, values_only=True))


class InputCheck:
    def __init__(self, path, kind, company):
        self.info = dict(workbook=path.name, kind=kind, company=company)
        self.rows = []
        self.checked = 0

    def inspect(self, sheet, row, column, field, value, valid, instruction, required=True, allow_documented=True, allow_na=True):
        if not required and not _has(value):
            return
        self.checked += 1
        if not _has(value):
            code = "missing_value"
            issue = "This required field is blank. " + instruction
        elif (allow_documented and _text(value).casefold()=="not_found") or (allow_na and allow_documented and _text(value).casefold() in NA) or valid(value):
            return
        else:
            code, issue = "invalid_format", instruction
        self.rows.append(dict(**self.info, sheet=sheet, row=row, cell=f"{get_column_letter(column)}{row}",
                              field=field, issue=issue, code=code))

    def numeric(self, sheet, row, col, field, value, *, required=True, decimal_rate=False, committee=False):
        def valid(v):
            if committee and isinstance(v,str) and DECIMAL.fullmatch(v.strip()):
                v = float(v)
            return _number(v) and (not decimal_rate or 0 <= v <= 1)
        message = ("Enter a decimal proportion from 0 to 1 (for example 0.19 for 19%)." if decimal_rate
                   else "Enter a number in the value cell. Put the scale or units in the designated field.")
        self.inspect(sheet,row,col,field,value,valid,message,required,allow_na=committee)

    def scale(self, sheet, row, col, field, value):
        self.inspect(sheet,row,col,field,value,lambda v:v in SCALES,
                     "Use units, k, m or bn for a monetary amount.",allow_documented=False)


def _values(check, values, active, loans, deposits):
    # The flag on one row selects a source for the variable, item and year.
    # Cache-free workbooks still expose which position is active and which
    # accounting alternative was entered. Defer conditional historical years
    # if their calculated classification is unavailable.
    groups = defaultdict(list)
    for i,r in enumerate(values[5:],6):
        if _has(r[6]):
            groups[(r[6],r[7],r[8])].append((i,r))
    supplied = {(var,year) for (var,item,year),records in groups.items()
                if any(_has(r[11]) and _text(r[17]).upper()=="Y" for _,r in records)}
    for (var,item,year), records in groups.items():
        if isinstance(item,str) and item.startswith("P") and item not in active or item=="C1" and not loans:
            continue
        if (var=="grp_int_expense" or var=="grp_debt" and year==2024) and not deposits:
            continue
        use_components = ("ebitda",year) not in supplied and any((key,year) in supplied for key in ("ebit","da"))
        if var in ("ebit","da") and not use_components or var=="ebitda" and use_components:
            continue
        if var in ("ebitda","ebit","da"):
            rows = records
        else:
            rows = [(i,r) for i,r in records if not _text(r[2]).casefold().startswith(("no:", "later:"))]
        if not rows:
            continue
        field = " / ".join(_text(x) for x in (var,item,year) if _has(x))
        selected = [(i,r) for i,r in rows if _text(r[17]).upper()=="Y"]
        if not selected:
            # One marker per required observation. Explicit N alternatives next
            # to a selected Y never trigger a separate missing-value finding.
            i,r = next(((i,r) for i,r in rows if _has(r[11])),rows[0])
            if _has(r[11]) or _text(r[2]).casefold()=="yes":
                check.inspect("Values",i,18,field+" / in use",r[17],lambda v:_text(v).upper()=="Y",
                              "Select one source for this variable, position and year by entering Y in its in-use cell.",
                              allow_documented=False)
            continue
        for i,r in selected:
            if not _has(r[2]) and var in ("int_group","int_income_total","int_expense_total","cur_tax") and year!=2025 and not _has(r[11]):
                continue
            check.numeric("Values",i,12,field,r[11])
            if _number(r[11]) and _text(r[10]).casefold()=="amount":
                check.scale("Values",i,13,field+" / scale",r[12])


def _company(book, path, committees, currency_copies):
    values = matrix(book,"Values",24,last=305)
    entities = matrix(book,"Entities",7,last=19)
    old = bool(re.search(r"\bv0\.5(?:0|2)?\b",_text(values[0][0])))
    name = _text(values[2][1])
    header_currency = next((_text(v).upper() for v in values[2][4:6] if _has(v)), "")
    if old and (not name or not header_currency):
        from legacy_company import company_identity
        try:
            name, header_currency = company_identity(values,matrix(book,"Sources",6,last=105))
        except ValueError:
            pass
    check = InputCheck(path,"company",name or path.stem)
    check.inspect("Values",3,2,"company name",name,lambda s:isinstance(s,str),"Enter the company name.",allow_documented=False)
    col = 6 if old else 5
    if _has(values[2][4]):
        col = 5
    elif _has(values[2][5]):
        col = 6
    check.inspect("Values",3,col,"reporting currency",header_currency,lambda v:bool(re.fullmatch(r"[A-Z]{3}",v)),
                  "Enter a three-letter reporting currency code, such as EUR.",allow_documented=False)
    home = _text(entities[5][1]).upper()
    positions = {}
    for i,r in enumerate(matrix(book,"Positions",10,6,11),6):
        if not any(_has(v) for v in r[1:4]):
            continue
        pid = _text(r[0])
        check.inspect("Positions",i,2,pid+" counterparty",r[1],lambda v:isinstance(v,str),"Enter the counterparty name or record NOT_FOUND.")
        # An absent residence documented as undisclosed in the register note is
        # an evidence limitation already explained by the publication.
        note = _text(r[8]).casefold()
        country_not_found = bool(re.search(r"countr(?:y|ies).*?(?:not (?:given|stated|disclosed|reported)|unknown)",note))
        check.inspect("Positions",i,3,pid+" country",r[2],lambda v:bool(COUNTRY.fullmatch(_text(v).upper())),
                      "Enter the two-letter counterparty country code or record NOT_FOUND.",required=not country_not_found)
        check.inspect("Positions",i,4,pid+" direction",r[3],lambda v:_text(v).casefold() in DIRECTIONS,
                      "Choose owed to the group or owed by the group.",allow_documented=False)
        if _text(r[3]).casefold()=="owed by the group" or _has(r[4]):
            check.inspect("Positions",i,5,pid+" included in cash",r[4],lambda v:_text(v).upper() in ("Y","N"),"Enter Y or N.")
        if _has(r[1]) and _text(r[3]).casefold() in DIRECTIONS:
            positions[pid] = _text(r[3]).casefold()
    loans, deposits = (any(direction==choice for direction in positions.values()) for choice in DIRECTIONS)
    _values(check,values,positions,loans,deposits)
    check.inspect("Entities",6,2,"home country",entities[5][1],lambda v:bool(COUNTRY.fullmatch(_text(v).upper())),
                  "Enter the two-letter home country code.",allow_documented=False)
    for i in [7,8,9]+([10,11,12] if loans else []):
        r=entities[i-1]
        if i in (8,11):
            check.inspect("Entities",i,2,_text(r[0]),r[1],lambda v:bool(COUNTRY.fullmatch(_text(v).upper())),
                          "Enter the two-letter country code or record NOT_FOUND.")
        else:
            check.inspect("Entities",i,2,_text(r[0]),r[1],lambda v:isinstance(v,str),"Enter the fact as text or record NOT_FOUND.")
    for i,r in enumerate(entities[15:19],16):
        if _text(r[5]).casefold().startswith("needed"):
            check.inspect("Entities",i,2,f"funding purpose / {r[0]}",r[1],lambda v:isinstance(v,str),
                          "Enter the stated purpose, or choose none stated.")
    for i,r in enumerate(matrix(book,"Terms",13,6,29),6):
        if r[0] in positions and not _text(r[3]).casefold().startswith("no:"):
            check.inspect("Terms",i,8,f"{r[0]} / {r[1]}",r[7],lambda v:isinstance(v,str) or _number(v) or isinstance(v,date),
                          "Enter the term as stated, or record NOT_FOUND.")
    for r in matrix(book,"Tax paid",12,6,6):
        check.numeric("Tax paid",6,6,"2025 domestic current income tax",r[5])
        if _number(r[5]):
            check.scale("Tax paid",6,7,"2025 domestic current income tax / scale",r[6])
    sheet = matrix(book,"Shared inputs",5,6,25)
    official = committee_inputs(dict(name=name,currency=header_currency,country=home),committees)
    for i,r in enumerate(sheet[:10],6):
        if not _has(r[0]) or ":" not in str(r[0]):
            continue
        key = str(r[0]).split(":")[0]
        required = key in ("rf","mrp","beta","price") or key=="tau_B" and deposits or key in ("tau_I","limit_ratio","limit_threshold") and loans
        if key=="mm_rate":
            required = header_currency not in currency_copies
        if _number(official.get(key)):
            required = False
        check.numeric("Shared inputs",i,2,key,r[1],required=required,decimal_rate=key in NONNEGATIVE_RATES)
    for i,r in enumerate(sheet[12:20],18):
        if not (_has(r[0]) or _has(r[1])):
            continue
        check.inspect("Shared inputs",i,1,"counterparty country code",r[0],lambda v:bool(COUNTRY.fullmatch(_text(v).upper())),
                      "Enter a two-letter counterparty country code.",allow_documented=False)
        check.numeric("Shared inputs",i,2,"statutory rate / "+_text(r[0]),r[1],
                      required=not _number(committees["rates"].get(_text(r[0]).upper())),decimal_rate=True)
    check.home = home
    check.currency = header_currency
    check.counterparty_countries = {_text(r[2]).upper() for r in matrix(book,"Positions",4,6,11) if _has(r[1]) and _has(r[3])}
    return check


def _is_date(value):
    if isinstance(value,date):
        return True
    for layout in ("%Y-%m-%d","%d.%m.%Y","%d/%m/%Y","%m/%d/%Y","%d %b %Y","%d %B %Y"):
        try:
            datetime.strptime(_text(value), layout)
            return True
        except ValueError:
            continue
    return False


def _committee(book,path,role,company_checks):
    form = matrix(book,role,14)
    check = InputCheck(path,"committee",role+" committee")
    # Country names, seat, year-end conventions and instructions are preprinted.
    # Only a student's entry in an input or its evidence activates a committee row.
    scalar_rows = {"Growth":(5,6,7),"Lending":tuple(range(5,13)),"Ownership":(34,)}[role]
    countries = {c.home for c in company_checks}
    currencies = {c.currency for c in company_checks}
    counterparties = {country for c in company_checks for country in c.counterparty_countries}
    financial_entry = any(_has(form[i-1][2]) or any(_has(v) for v in form[i-1][4:10]) for i in scalar_rows)
    if role=="Growth":
        financial_entry |= any(_has(form[i-1][1]) or _has(form[i-1][3]) for i in range(11,17))
    elif role=="Lending":
        financial_entry |= any(_has(form[i-1][2]) for i in range(17,20))
    else:
        financial_entry |= any(_text(r[3]).lower()=="decimal" and _has(r[2]) for r in form[37:])
    for i in scalar_rows:
        r=form[i-1]
        applies = _text(r[1]) in countries | currencies or _text(r[1]).casefold()=="all" and company_checks
        if any(_has(v) for v in (r[2],*r[4:10])) or financial_entry and applies:
            check.numeric(role,i,3,_text(r[0]),r[2],decimal_rate=role=="Ownership" or role=="Lending" and i in (5,6,8,9),committee=True)
    if role=="Growth":
        for i in range(11,17):
            r=form[i-1]
            matched = any(firm_match(c.info["company"], [_text(r[0])]) for c in company_checks)
            if any(_has(r[k]) for k in (1,2,3,7,8,9)) or financial_entry and matched:
                for col,label in [(2,"equity beta"),(4,"share price")]:
                    check.numeric(role,i,col,_text(r[0])+" / "+label,r[col-1],committee=True)
    elif role=="Lending":
        for i in range(17,20):
            r=form[i-1]
            matched = any(firm_match(c.info["company"], [_text(r[0])]) for c in company_checks)
            if any(_has(v) for v in (r[2],*r[4:10])) or financial_entry and matched:
                check.numeric(role,i,3,_text(r[0])+" / municipal multiplier (%)",r[2],committee=True)
    else:
        for i,r in enumerate(form[37:],38):
            if _text(r[0]).startswith("Access test:"):
                break
            applies = _text(r[0]) in counterparties - {"DE", "PL"}  # delegated to Lending for these two countries
            if _text(r[3]).casefold()!="decimal" or not (any(_has(v) for v in (r[2],*r[4:10])) or financial_entry and applies):
                continue
            check.inspect(role,i,1,"statutory country code",r[0],lambda v:bool(COUNTRY.fullmatch(_text(v).upper())),
                          "Enter a two-letter country code.",allow_documented=False)
            check.numeric(role,i,3,"statutory rate / "+_text(r[0]),r[2],decimal_rate=True,committee=True)
    marker = next((i for i,r in enumerate(form) if _text(r[0]).startswith("Access test:")),None)
    if marker is not None:
        for i,r in enumerate(form[marker+2:],marker+3):
            if not any(_has(v) for v in r[:7]):
                continue
            for col,label in [(1,"firm"),(2,"date"),(3,"route"),(5,"result")]:
                check.inspect(role,i,col,"access test / "+label,r[col-1],
                              _is_date if col==2 else lambda v:isinstance(v,str) and bool(v.strip()),
                              "Enter a calendar date." if col==2 else "Enter the "+label+" for this recorded access attempt.")
    return check


def check_workbooks(paths, dataset=None):
    """Report only missing or incorrectly formatted workbook input cells, never numeric comparisons."""
    paths = sorted({Path(p) for p in paths},key=lambda p:(p.name.casefold(),str(p)))
    opened = []
    companies, committee_paths = [], []
    try:
        # Keep the sheet selection for the entered set; committee files are optional.
        currency_copies = set()
        for path in paths:
            book = load_workbook(path,read_only=True,data_only=True)
            opened.append(book)
            if "Values" in book and "Positions" in book:
                companies.append((path,book))
                header = matrix(book,"Values",6,3,3)[0]
                currency = next((_text(v).upper() for v in header[4:6] if _has(v)),"")
                if currency and any(_number(r[1]) for r in matrix(book,"Shared inputs",2,13,13)):
                    currency_copies.add(currency)
            else:
                role = next((s for s in ("Growth","Lending","Ownership") if s in book),None)
                if not role:
                    raise ValueError(f"{path.name}: unsupported FiLaby workbook")
                committee_paths.append((path,book,role))
        committees = read_committees([p for p,_,_ in committee_paths],publication=True)
        checks = [_company(book,p,committees,currency_copies) for p,book in companies]
        committee_checks = [_committee(book,p,role,checks) for p,book,role in committee_paths]
        checks.extend(committee_checks)
    finally:
        for book in opened:
            book.close()
    checks.sort(key=lambda check:(check.info["kind"]=="committee", check.info["company"].casefold()))
    rows = [r for check in checks for r in check.rows]
    codes = Counter(r["code"] for r in rows)
    return dict(rows=rows, summary=dict(workbooks=len(checks),
                checked_cells=sum(c.checked for c in checks), issues=len(rows), missing_values=codes["missing_value"],
                invalid_formats=codes["invalid_format"], flagged_workbooks=sum(bool(c.rows) for c in checks)))
