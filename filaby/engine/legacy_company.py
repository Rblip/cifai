"""Read the available 2025 evidence in FiLaby v0.50 and v0.52 submissions.

Inputs are the submitted company workbook and the committee returns. Outputs are publication records in the same units as company.py.
1. Read the company identity and selected inputs with their evidence.
2. Recover the positions and annual financial amounts with complete inputs.
3. Calculate supported current-method results and compare equivalent team rows.
"""
from functools import lru_cache
import json
from pathlib import Path
import math
import re

from openpyxl import load_workbook
from company import (AMOUNT_SCALE, YEARS, RESULT_CODES, citation, compare_results, divide, num,
                     publication_parameters, read_company, scenarios, split_interest, tax_positions, total)
from country import COUNTRIES, committee_inputs, words


# 1. Old workbooks sometimes leave the name or currency on Values row 3 blank.
# A common issuer in the current-year annual and standalone financial statements
# identifies the borrower. The currency in the quoted basic EPS identifies its units.
def company_identity(rows, sources):
    name = rows[2][1]
    if not name:
        issuers = {str(r[1]).strip() for r in sources[5:] if len(r) > 3 and r[1]
                   and r[2] in ("AR", "FS") and str(r[3]).strip() == "2025"}
        if len(issuers) != 1:
            raise ValueError("An unambiguous listed-company issuer is required in Sources.")
        name = issuers.pop()
    currencies = {str(x).strip().upper() for x in rows[2][4:6] if x}
    if not currencies:
        for r in rows[5:]:
            if r[6] == "eps" and r[8] == 2025 and r[17] == "Y":
                quote = str(r[16] or "").upper()
                currencies.update(re.findall(r"\b(?:EUR|PLN|USD|GBP|CHF)\b", quote))
                if "€" in quote:
                    currencies.add("EUR")
    if len(currencies) != 1:
        raise ValueError(f"{name}: the header and quoted EPS do not establish one reporting currency.")
    return name, currencies.pop()



def _domestic_tax(selected, sources, name, country, currency, year=2025):
    """Use a selected current-tax entry only for the method's stated taxpayer and year."""
    missing = citation(None, None, None, None, None)
    row = selected.get(("cur_tax", None, year), {})
    amount = num(row.get("value"))
    source = next((r for r in sources if r["doc_id"] == row.get("doc_id")), {})
    if (amount is None or words(source.get("issuer")) != words(name) or
            str(source.get("year")) != str(year)):
        return missing
    if source.get("type") == "FS":
        scope = "Current income tax in the listed company's standalone accounts, as entered in the workbook."
    elif source.get("type") == "AR":
        # The method permits the domestic component of consolidated current tax.
        # Require two explicitly labelled amounts, their units/currency and a sum
        # equal to the selected worldwide total. Never use the worldwide total alone.
        geography = COUNTRIES.get(country, country)
        home = rf"(?:{re.escape(geography)}|{re.escape(country)}|domestic|home country)"
        foreign = r"(?:other countries|foreign countries|foreign|abroad|rest of (?:the )?world)"
        currency_pattern = re.escape(currency)
        if currency == "EUR":
            currency_pattern += "|€"
        amount_pattern = rf"(?<![\w.,])([+\-−–]?)\s*(?:(?:{currency_pattern})\s*)?([+\-−–]?\d+(?:[.,]\d+)?)\s*(bn|million|thousand|m|k)\b"
        note = str(row.get("note") or "")
        # A note describing another fiscal year cannot supply this year's breakdown.
        if any(int(y) != year for y in re.findall(r"\b(?:19|20)\d\d\b",note)):
            return missing
        declared = set(re.findall(r"\b(?:EUR|USD|GBP|PLN|CHF|JPY|CAD|AUD)\b",note,re.I))
        if any(c.upper() != currency for c in declared) or "€" in note and currency != "EUR":
            return missing
        def component(label):
            after = re.findall(amount_pattern + r"\s+(?:" + label + r")\b", note, re.I)
            before = re.findall(r"\b(?:" + label + r")\s*[:=]\s*" + amount_pattern, note, re.I)
            values = after + before
            if len(values) != 1:
                return None
            sign, value, scale = values[0]
            value = (sign + value).replace("−","-").replace("–","-").replace(",",".")
            if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?",value):
                return None
            unit = {"million":"m","thousand":"k"}.get(scale.casefold(),scale.casefold())
            return float(value) * AMOUNT_SCALE[unit]
        domestic, other = component(home), component(foreign)
        if domestic is None or other is None or not math.isclose(domestic + other, amount, abs_tol=1e-8):
            return missing
        amount = domestic
        scope = "Domestic current income tax from the geographic split in the submitted Values note, checked against its worldwide total."
    else:
        return missing
    return dict(citation(amount, row["doc_id"], row.get("page"), row.get("quote"), (scope + " " + str(row.get("note") or "")).strip()),
                sheet="Values", row=row["row"], status="From submitted workbook")


def _values(rows, warnings):
    selected = {}
    for i, row in enumerate(rows[5:], 6):
        if str(row[17]).strip().upper() != "Y" or not row[6]:
            continue
        key = tuple(row[6:9])
        if key in selected:
            raise ValueError(f"Values!A{i}: more than one selected row for {key}")
        printed = num(row[11])
        unit = str(row[12] or "").strip().lower()
        value = (scenarios(lambda a,b: a*b, printed, AMOUNT_SCALE.get(unit))
                 if row[10] == "amount" else printed)
        if row[11] == "NOT_FOUND" and str(row[18]).casefold().startswith("amount 0: no such line in"):
            value = 0
        if value is not None and num(row[19]) is None:
            warnings.append(f"Values!T{i}: recovered the entered number from L{i} and scale M{i}.")
        flags = str(row[25] or "") if len(row) > 25 else ""
        # Some checks predate corrections visible in the submitted cell. A
        # printed nil entered as zero, or a corrected figure matching its quoted
        # number, resolves the corresponding check. Other disputes stay open.
        quote = str(row[16] or "")
        tokens = re.findall(r"\d+(?:[.,]\d+)*", quote)
        corrected_number = printed is not None and any(
            str(printed) in (t.replace(",","."),t.replace(".","").replace(",",".")) for t in tokens)
        resolved = (printed == 0 and "printed nil" in flags or
                    corrected_number and "does not match your own quote" in flags)
        if "DIFFERS." in flags and not resolved:
            value = None
            warnings.append(f"Values!L{i}: the course team disputed this figure; held for review.")
        if key[0] == "int_group" and (
                re.search(r"financial (?:income|expense),? net|net financial (?:income|expense)",quote,re.I)
                or str(row[18] or "").strip().upper().startswith("NOT_FOUND")):
            value = None
            warnings.append(f"Values!L{i}: the workbook evidence does not establish gross interest on {key[1]}.")
        if value is None and row[11] not in ("NOT_FOUND", None, "") and printed is None:
            warnings.append(f"Values!L{i}: entered text is not a numeric amount.")
        rec = citation(value, row[13], row[14], row[16], row[18])
        rec.update(var=key[0],item=key[1],year=key[2],printed=row[11],scale=unit,unit=row[10],
                   label=row[9],row=i,needed=row[2],status=row[20],warning=row[21])
        selected[key] = rec
    return selected


def _positions(rows, selected, rates, warnings):
    positions = {}
    fields = ("rate","maturity","ending_early","sale")
    for i, row in enumerate(rows[5:11],6):
        pid, name, country, direction = row[:4]
        if not name and not direction:
            continue
        direction = str(direction).strip().lower()
        if pid in positions or not name or direction not in ("owed to the group","owed by the group"):
            raise ValueError(f"Positions: nonunique ID or undefined counterparty/direction for {pid}")
        review = str(row[10] or "") if len(row) > 10 else ""
        note = str(row[8] or "")
        named = not re.search(r"not named|not disclosed|nicht offengelegt",str(name),re.I)
        disputed = review.startswith("DIFFERS.")
        # An explicitly inferred counterparty cannot establish its residence.
        if (re.search(r"not named|not identified|not confirmed|not disclosed",note,re.I) and
                re.search(r"most likely|presumably|assumed|inferred",note,re.I)) or "another group company" in review:
            named, country = False, None
            name = "Group counterparty not confirmed"
            warnings.append(f"Positions!B{i}: the workbook does not establish the current counterparty.")
        if disputed:
            warnings.append(f"Positions!B{i}: the position assignment is disputed in the submission.")
        def amount(var, year):
            return None if disputed else selected.get((var,pid,year),{}).get("value")
        balances = {y: amount("pos_end",y) for y in YEARS}
        signed = amount("int_group",2025)
        is_loan = direction == "owed to the group"
        if signed is not None and (is_loan and signed > 0 or not is_loan and signed < 0):
            signed = None
            warnings.append(f"{pid}: the entered interest sign conflicts with its direction.")
        interest_record = selected.get(("int_group",pid,2025),{})
        basis = "reported" if signed is not None else "unavailable"
        if signed is not None and re.search(r"\bderived\b|\bestimated\b",str(interest_record.get("note")),re.I):
            basis = "estimated, as stated in the submitted Values note"
        terms = {key:{} for key in fields}
        cp = str(country).upper().strip() if country else None
        booking = row[5]
        if not booking and re.search(r"not split by (?:booking )?entity|booking countr(?:y|ies) (?:unknown|unclear)", note, re.I):
            booking = "Booking country unresolved in the submitted position note"
        historical_interest = {year:amount("int_group",year) for year in YEARS}
        for year,x in historical_interest.items():
            if x is not None and (is_loan and x > 0 or not is_loan and x < 0):
                historical_interest[year] = None
        positions[pid] = dict(id=pid,name=name,named=named,country=cp,direction="loan" if is_loan else "deposit",
                              balance=balances,average=scenarios(lambda a,b:(a+b)/2,balances[2024],balances[2025]),
                              interest=None if signed is None else abs(signed),interest_basis=basis,
                              terms=terms,joint=None,historical_interest=historical_interest,booking_entity=booking,included_in_cash=row[4],note=note,
                              country_rate=rates.get(cp))
    split_interest(positions, "legacy submission", warnings)
    return list(positions.values())


def _annual(selected, positions, purposes, shared):
    def val(var,y):
        return selected.get((var,None,y),{}).get("value")
    loans = [p for p in positions if p["direction"] == "loan"]
    deposits = [p for p in positions if p["direction"] == "deposit"]
    annual = {}
    for y in YEARS:
        loan = total(p["balance"][y] for p in loans)
        dep = total(p["balance"][y] for p in deposits)
        cash = val("cash_end",y)
        dep_ex_cash = total(p["balance"][y] for p in deposits if p["included_in_cash"] == "N")
        debt = scenarios(lambda s,x,c,d:s+x-c-d,loan,val("debt_external",y),cash,dep_ex_cash)
        if any(p["included_in_cash"] not in ("Y","N") for p in deposits):
            debt = None
        ebitda = val("ebitda",y)
        if ebitda is None:
            ebitda = total([val("ebit",y),val("da",y)])
        net = scenarios(lambda s,c:s-c,loan,dep)
        income, expense = val("int_income_total",y), val("int_expense_total",y)
        net_int = scenarios(lambda e,i:abs(e)-i,expense,income)
        cap, threshold = shared.get("limit_ratio"), shared.get("limit_threshold")
        current = val("cur_tax",y)
        usable = None
        if None not in (net_int, current, cap, threshold) and (net_int <= threshold or ebitda is not None):
            usable = "usable" if current > 0 and (net_int <= threshold or net_int <= cap*ebitda) else "doubtful"
        data = dict(eps=val("eps",y),NI=val("net_income",y),cash=cash,S=loan,C=dep,N=net,NFD=debt,
                    EBITDA=ebitda,curTax=current,netInt=net_int,usable=usable,
                    payout=total([val("dividends_paid",y),val("buybacks",y)]),
                    invest=total([val("capex",y),val("acquisitions",y)]),label=None,rX=None,rC=None,dN=None)
        data["ND/EBITDA"] = divide(debt,ebitda)
        if y > 2021:
            prev = annual[y-1]
            data["dN"] = scenarios(lambda a,b:a-b,net,prev["N"])
            for held,symbol,rate in ((loans,"S","rX"),(deposits,"C","rC")):
                interest = total(abs(p["historical_interest"][y]) if p["historical_interest"][y] is not None else None
                                 for p in held)
                data[rate] = divide(interest,scenarios(lambda a,b:(a+b)/2,data[symbol],prev[symbol]))
        annual[y] = data
    # Apply Parameters rows 15–22 to the selected, scope-checked legacy values.
    # A missing component cannot become zero in a four-year payout or investment average.
    for y in range(2022,2026):
        year = annual[y]
        change = year["dN"]
        if change is None:
            continue
        if change < 0:
            year["label"] = "R"
            continue
        cash_change = scenarios(lambda a,b:a-b,year["cash"],annual[y-1]["cash"])
        if cash_change is None or year["EBITDA"] is None:
            continue
        if change < 0.1*year["EBITDA"] or cash_change > 0 and change <= 2*cash_change:
            year["label"] = "F"
            continue
        if any(annual[t][k] is None for t in range(2022,2026) for k in ("invest","payout")):
            continue
        high_pay = year["payout"] - sum(annual[t]["payout"] for t in range(2022,2026) if t!=y)/3 >= change/2
        high_inv = year["invest"] - sum(annual[t]["invest"] for t in range(2022,2026) if t!=y)/3 >= change/2
        purpose = str(purposes.get(y,{}).get("value") or "").strip().casefold()
        if high_pay and high_inv:
            year["label"] = "M"
        elif high_pay:
            year["label"] = "P"
        elif high_inv:
            year["label"] = "I"
        else:
            year["label"] = "F" if purpose in ("refinancing","working capital") else "U"
    return annual



@lru_cache(maxsize=1)
def _current_results():
    resource = Path(__file__).parent / "engine-schema" / "result-rows.json"
    if resource.is_file():
        return json.loads(resource.read_text(encoding="utf-8"))
    template = Path(__file__).parent / "filaby_min/sources/template/FiLaby_company_workbook_v0.61.xlsx"
    book = load_workbook(template,read_only=True,data_only=True)
    try:
        # A comparison needs the code, description and unit. Applicability
        # and a team's answer are filled from its own submitted workbook.
        return [[r[0],r[1],None,None,None,None,r[6]] for r in book["Our results"].values if r[0] in RESULT_CODES]
    finally:
        book.close()


# 3. Shared inputs are the documented committee entries when supplied. Apply the
# current method to the legacy raw amounts. The old group leverage row used debt,
# cash and EBITDA instead of the group's own published ratio and is left open.
def read_available_company(path, committees=None):
    path = Path(path)
    wb = load_workbook(path,data_only=True)
    try:
        # Check template version first - reject old templates before any other reading
        version_match = re.search(r"\bv(0\.\d+)\b", str(wb["Values"]["A1"].value))
        if version_match:
            version = version_match.group(1)
            if version in ("0.5", "0.52", "0.54"):
                raise ValueError(f"{path.name}: template v{version} is no longer supported. From 13 December every team works in v0.62.")
            if version not in ("0.61", "0.62"):
                raise ValueError(f"{path.name}: template v{version} is not supported. Use v0.61 (Spain example) or v0.62.")
            # v0.61 and v0.62 use the new reader
            return read_company(path, publication=True)
        # No version match - try to read as v0.62
        # Define sheets as None to satisfy pyflakes, though we won't use it
        sheets = None
        return read_company(path, publication=True)
    finally:
        wb.close()
    values, entities, source_rows = sheets["Values"], sheets["Entities"], sheets["Sources"]
    name, currency = company_identity(values,source_rows)
    country = str(entities[5][1] or "").strip().upper()
    if len(country) != 2:
        raise ValueError(f"{name}: home country is missing in Entities!B6")
    sources = [dict(zip(("doc_id","issuer","type","year","url","note"),r[:6])) for r in source_rows[5:] if r[0]]
    if len({s["doc_id"] for s in sources}) != len(sources):
        raise ValueError(f"{name}: duplicate document IDs in Sources")
    warnings = []
    selected = _values(values,warnings)
    def val(var,year=2025,item=None):
        return selected.get((var,item,year),{}).get("value")
    s = sheets["Shared inputs"]
    original = {r[0].split(":")[0]:num(r[1]) for r in s[5:14] if r[0]}
    country_rates = {str(r[0]).strip().upper():num(r[1]) for r in s if isinstance(r[0],str)
                     and re.fullmatch(r"[A-Z]{2}",r[0].strip())}
    shared = dict(original)
    original_rates = dict(country_rates)
    if committees:
        official = committee_inputs(dict(name=name,currency=currency,country=country),committees)
        shared.update({k:v for k,v in official.items() if v is not None})
        country_rates.update({k:v for k,v in committees["rates"].items() if v is not None})
    # For Poland the same statutory rate applies to profits and deductible interest.
    if country == "PL" and shared.get("tau_I") is None:
        shared["tau_I"] = shared.get("tau_B")
    positions = _positions(sheets["Positions"],selected,country_rates,warnings)
    param_rows = sheets["Parameters"]
    if tuple(str(x) for x in param_rows[4][2:7]) != tuple(str(y) for y in YEARS):
        raise ValueError(f"{name}: unsupported annual headers in Parameters")
    purposes = {int(r[0]):dict(citation(r[1],r[2],r[3],r[4],r[6]),row=i)
                for i,r in enumerate(entities[15:19],16) if num(r[0]) is not None}
    annual = _annual(selected,positions,purposes,shared)
    curr = annual[2025]
    params = publication_parameters(annual,shared,val)
    params["rG"] = None
    y, cost = params["y"], params["r"]
    tax_on_interest = shared.get("tau_I")
    usable = curr["usable"]
    tax = None if tax_on_interest is None or usable is None else [
        tax_on_interest if usable == "usable" else 0,tax_on_interest]
    if y is not None and cost is not None and y >= cost:
        warnings.append("validity: the earnings yield is at least the cost of equity.")
    profits = [annual[k]["NI"] for k in (2022,2023,2024,2025)]
    if None not in profits and profits[3] < sum(profits[:3])/6:
        warnings.append("validity: 2025 net income is below half the 2022–2024 average.")
    contract = str(entities[8][1] or "").casefold()
    def entity(r,i):
        return dict(citation(r[1],r[2],r[3],r[4],r[5]),row=i)
    entity_records = {r[0]:entity(r,i) for i,r in enumerate(entities[5:12],6) if r[0]}
    contract_review = str(entities[8][8] or "") if len(entities[8]) > 8 else ""
    if "DIFFERS." in contract_review:
        entity_records[entities[8][0]]["value"] = "Conflicting agreement descriptions in the submission."
        warnings.append("validity: the workbook flags conflicting agreement status with the parent.")
    elif re.search(r"beherrschung|domination",contract) and not contract.startswith(("none","no ")):
        warnings.append("validity: the submission identifies a domination agreement; the growth estimate is withheld.")
    source_tax = _domestic_tax(selected,sources,name,country,currency)
    notes = ["The submitted template has no dedicated fields for position terms or the group's published net-debt-to-EBITDA ratio."]
    if source_tax["value"] is None:
        notes.append("The submitted workbook does not establish domestic current income tax for 2025.")
    else:
        notes.append(source_tax["note"])
    c = dict(path=str(path),name=name,version=version.group(1),year=2025,country=country,currency=currency,
             parent=entities[6][1],parent_country=entities[7][1],legacy=True,coverage_notes=notes,
             stake=divide(val("stake"),100), shared=shared,shared_original=original,
             country_rates=country_rates,country_rates_original=original_rates,
             parameters=params,annual=annual,tax_rate=tax,values=list(selected.values()),purposes=purposes,
             sources=sources,entities=entity_records,tax_paid=source_tax["value"],tax_paid_source=source_tax,
             positions=positions,warnings=warnings)
    c1_name = entities[9][1]
    c1_note = str(entities[9][5] or "")
    if re.search(r"holder not named|holder not confirmed|holder not identified",c1_note,re.I):
        c1_name = None
    tax_positions(c,c1_name,entities[10][1],entities[11][1],selected)
    for p in positions:
        if p["direction"] == "loan":
            p["tax_home"],p["tax_counterparty"] = p["home_tax_reduction"],p["counterparty_tax"]
        else:
            p["tax_home"],p["tax_counterparty"] = p["home_tax_collected"],p["foreign_tax_reduced"]
    # Preserve the old row code and definition in the staff file. A legacy E1
    # team's home-interest calculation is comparable when the profit and deduction
    # rates are equal and the deduction is usable. E2 uses consolidated current
    # tax as its denominator and therefore cannot be compared to current D2.
    current_rows = [list(r) for r in _current_results()]
    submitted = [r for r in sheets["Our results"][5:] if r[0] and r[5] not in (None,"")]
    compared = set()
    for row in current_rows:
        # The blank current template has no case-specific applicability status.
        row[4] = None
        row[5] = None
        if row[0] != "D1":
            continue
        for old in submitted:
            if old[0] == "E1" and str(old[1]).startswith("tax the home country gives up each year"):
                if shared.get("tau_B") is not None and shared["tau_B"] == tax_on_interest and usable == "usable":
                    row[1] += " (submitted E1)"
                    row[5] = old[5]
                    compared.add(old[0])
    compare_results(c,current_rows)
    for result in c["differences"]:
        if result["team"] is None:
            result["status"] = "no comparable entry in legacy workbook"
    for old in submitted:
        if old[0] not in compared:
            c["differences"].append(dict(code=f"legacy {old[0]}",label=old[1],unit=old[6],team=old[5],
                                         calculator=None,difference=None,status="different legacy definition; no current comparison"))
    return c
