"""Read a recalculated FiLaby company workbook and produce company results.

Input: one company workbook in the v0.61 or v0.62 layout. Output: records for
company documents, country totals and the comparison with the team's answers.
Money is in thousands of reporting currency, except for per-share figures.
Rates and shares are fractions, except where comparison units say otherwise.

1. Read the selected inputs, their sources and the cached Parameters.
2. Split interest reported for several positions together.
3. Calculate the tax and stake test separately for each position.
4. Calculate and compare the rows of Our results.
"""

import math
import re
from itertools import product
from pathlib import Path

from openpyxl import load_workbook


YEARS = range(2021, 2026)
AMOUNT_SCALE = {"units": 0.001, "k": 1, "m": 1000, "bn": 1000000}
RESULT_CODES = [f"{block}{i}" for block, count in (("A", 7), ("B", 9), ("C", 3), ("D", 5))
                for i in range(1, count + 1)]


def num(x):
    return x if type(x) in (float, int) and math.isfinite(x) else None


def divide(x, y):
    return x / y if num(x) is not None and num(y) not in (0, None) else None


def bounds(x):
    if num(x) is not None:
        return [x, x]
    if isinstance(x, (list, tuple)) and len(x) == 2 and all(num(v) is not None for v in x):
        return list(x)
    return None


def scenarios(formula, *inputs):
    # Evaluate each combination of endpoints. An undefined scenario cannot be
    # collapsed to the finite result for another scenario.
    ranges = [bounds(x) for x in inputs]
    if not all(ranges):
        return None
    try:
        results = [formula(*args) for args in product(*ranges)]
    except ZeroDivisionError:
        return None
    if not all(num(x) is not None for x in results):
        return None
    return min(results) if min(results) == max(results) else [min(results), max(results)]


def total(values):
    ranges = [bounds(v) for v in values]
    if not all(ranges):
        return None
    low, high = sum(v[0] for v in ranges), sum(v[1] for v in ranges)
    return low if low == high else [low, high]


def citation(value, doc_id, page, quote, note):
    return dict(value=value, doc_id=doc_id, page=page, quote=quote, note=note)


def same_name(a, b):
    return bool(a and b and " ".join(str(a).casefold().split()) == " ".join(str(b).casefold().split()))


def publication_parameters(annual, shared, val):
    """Recover the published assessment symbols from usable submitted inputs only."""
    now = annual[2025]
    y = divide(now["eps"], shared.get("price"))
    cost = scenarios(lambda rf,b,m: rf+b*m, shared.get("rf"),shared.get("beta"),shared.get("mrp"))
    equity = scenarios(lambda price,ni,eps: price*ni/eps, shared.get("price"),now["NI"],now["eps"])
    tau = shared.get("tau_I") if now["usable"]=="usable" else None
    unlevered = scenarios(lambda m,d,r,x,t:(m*r+(1-t)*d*x)/(m+(1-t)*d), equity,now["NFD"],cost,now["rX"],tau)
    income, expense = val("cp_int_income",item="C1"), val("cp_int_expense",item="C1")
    funding = divide(expense,income)
    theta = None if funding is None else max(0,min(1,1-funding))
    taxable = scenarios(lambda p,i:p-i, val("cp_pbt",item="C1"),val("cp_particip",item="C1"))
    paid_rate = divide(val("cp_tax",item="C1"),taxable)
    lender_rate = scenarios(max,paid_rate,shared.get("min_tax"))
    debt = scenarios(lambda a,b:(a+b)/2,val("cp_borrowing",2024,"C1"),val("cp_borrowing",2025,"C1"))
    
    # D-156: lender's accounts combine lines
    cp_int_income_val = val("cp_int_income", item="C1")
    cp_particip_val = val("cp_particip", item="C1")
    has_financial_debt = debt is not None and (debt[0] > 0 if isinstance(debt, list) else debt > 0)
    
    if cp_int_income_val is None and not has_financial_debt:
        # Interest income shown only with dividends and no financial debt: theta = 1
        theta = 1
    
    if cp_particip_val is None:
        # Participation income shown only with other income: tau_L from min_tax to statutory rate
        # Otherwise: tau_R from 0 to statutory rate
        min_tax = shared.get("min_tax")
        statutory_rate = now.get("rC") or shared.get("tau_B")
        if min_tax is not None and statutory_rate is not None:
            tauL = [min(min_tax, statutory_rate), max(min_tax, statutory_rate)]
            tauR = [0, statutory_rate]
        else:
            tauL = lender_rate
            tauR = scenarios(lambda f,r:f*r,theta,lender_rate) if theta is not None else None
    else:
        tauL = lender_rate
        tauR = scenarios(lambda f,r:f*r,theta,lender_rate) if theta is not None else None
    
    return {"y":y,"r":cost,"PE·GROCO":scenarios(lambda e,r:1/e-1/r,y,cost),
            "GROCO":scenarios(lambda e,r:1-e/r,y,cost),"P":equity,"NFD25":now["NFD"],"rU":unlevered,
            "theta":theta,"tauL":tauL,"tauR":tauR,
            "rL":divide(expense,debt),"rX":now["rX"],"rC":now["rC"],"mm":shared.get("mm_rate"),
            "grpND":val("grp_nd_ebitda")}


def _different_cache(cached, checked):
    if num(cached) is not None and num(checked) is not None:
        return not math.isclose(cached,checked,rel_tol=1e-10,abs_tol=1e-7)
    return cached!=checked


def read_company(path, *, publication=False):
    # 1. Read the workbook caches without executing formulas or changing the file.
    # A missing cache is different from a zero amount; the workbook must have
    # been saved after a full calculation in the spreadsheet application.
    with Path(path).open("rb") as stream:
        wb = load_workbook(stream, data_only=True)
    required = ("Values", "Positions", "Entities", "Terms", "Tax paid", "Sources",
                "Shared inputs", "Parameters", "Our results")
    if any(sheet not in wb for sheet in required):
        raise ValueError(f"{path}: expected a FiLaby v0.61 or v0.62 company workbook.")
    sheets = {sheet: list(wb[sheet].values) for sheet in required}
    values = sheets["Values"]
    version = re.search(r"\bv(0\.6[12])\b", str(values[0][0]))
    if not version:
        raise ValueError(f"{path}: unsupported workbook version in Values!A1: {values[0][0]!r}")
    name = values[2][1]
    currency_entries = {c for c in values[2][4:6] if c}
    if not name or len(currency_entries) != 1:
        raise ValueError(f"{path}: enter one company name and one reporting currency on Values row 3.")
    currency = currency_entries.pop()
    result_rows = [r for r in sheets["Our results"][5:] if r[0] in RESULT_CODES]
    if [r[0] for r in result_rows] != RESULT_CODES or not str(result_rows[0][1]).startswith("value from growth"):
        raise ValueError(f"{name}: the rows of Our results do not match the D-129 workbook.")
    warnings = []
    repaired = False
    def issue(message):
        nonlocal repaired
        if not publication:
            raise ValueError(f"{name}: {message}")
        warnings.append(message)
        repaired = True
    selected = {}
    for i, row in enumerate(values[5:], 6):
        var, item, year = row[6:9]
        if not var or str(row[17] or "").strip().upper() != "Y":
            continue
        key = (var, item, year)
        if key in selected:
            previous=selected[key]
            issue(f"Values!R{previous['row']} and R{i} both select {var} {item or ''} {year}. "
                  "Its value is unavailable until exactly one source row is selected.")
            previous["value"]=None
            previous["warning"]="Conflicting selected rows"
            continue
        printed, scale, doc_id, page = row[11:15]
        amount = num(row[19])
        problem = None
        if num(printed) is not None:
            expected = printed if row[10] != "amount" else scenarios(lambda x,y:x*y,printed,AMOUNT_SCALE.get(scale))
            if expected is None:
                problem=f"Values!M{i}: unsupported or empty monetary scale for Values!L{i}; amount unavailable."
                amount=None
            elif amount is None or not math.isclose(expected,amount,rel_tol=1e-10,abs_tol=1e-10):
                problem=f"Values!T{i}: printed and cached values disagree or the cache is missing. Check the scale and recalculate."
                # Scaling is a direct identity; no saved dependent assessment
                # is trusted after the normalized value had to be reconstructed.
                amount=expected
        elif printed not in ("NOT_FOUND", None, ""):
            problem=f"Values!L{i} is neither a number nor NOT_FOUND; amount unavailable."
            amount=None
        elif printed == "NOT_FOUND" and str(row[18] or "").casefold().startswith("amount 0:"):
            amount=0
        else:
            if amount is not None:
                problem=f"Values!T{i} has a number without a usable entered value in L{i}; amount unavailable."
            amount=None
        if problem:
            issue(problem)
        rec = citation(amount, doc_id, page, row[16], row[18])
        rec.update(var=var, item=item, year=year, printed=printed, scale=scale,
                   label=row[9], unit=row[10],
                   row=i, needed=row[2], status=row[20], warning=problem or row[21])
        selected[key] = rec

    def val(var, year=2025, item=None):
        return selected.get((var, item, year), {}).get("value")

    parameters_sheet = sheets["Parameters"]
    if tuple(str(x) for x in parameters_sheet[4][2:7]) != tuple(str(y) for y in YEARS):
        raise ValueError(f"{name}: Parameters year headers do not cover 2021–2025.")
    annual = {year: {} for year in YEARS}
    for row in parameters_sheet[5:33]:
        for col, year in enumerate(YEARS, 2):
            annual[year][row[0]] = row[col]
    
    # Normalize v0.62 deduction parameter: accept both 'usable' and 'savesTax' symbols
    # and both 'usable'/'doubtful' and 'saves tax'/'may not save tax' values
    def normalize_deduction_value(value):
        """Normalize deduction parameter values to internal 'usable'/'doubtful' representation."""
        if value is None:
            return None
        value_str = str(value).lower().replace(" ", "_").replace("-", "_")
        if value_str in ("saves_tax", "saves tax", "usable"):
            return "usable"
        elif value_str in ("may_not_save_tax", "may not save tax", "doubtful"):
            return "doubtful"
        else:
            return value  # Keep original if not recognized
    
    for year in YEARS:
        # Check if we have savesTax (v0.62) or usable (v0.61)
        savesTax_value = annual[year].get("savesTax")
        usable_value = annual[year].get("usable")
        
        if savesTax_value is not None:
            # v0.62 format: normalize and store as usable
            annual[year]["usable"] = normalize_deduction_value(savesTax_value)
        elif usable_value is not None:
            # v0.61 format: normalize existing usable value
            annual[year]["usable"] = normalize_deduction_value(usable_value)
        else:
            # Neither exists, ensure usable is set to None
            annual[year]["usable"] = None
    parameters = {}
    for row in parameters_sheet[35:]:
        if row[0] == "Warnings":
            break
        if row[0]:
            parameters[row[0]] = row[2]
    if not {"y", "r", "PE·GROCO", "tauR", "rX", "rU"} <= parameters.keys():
        raise ValueError(f"{name}: missing assessment symbols on Parameters.")
    empty_caches = not any(num(v) is not None for y in annual.values() for v in y.values())
    if empty_caches:
        issue("Parameters!C6:G58 has no cached annual results. Recalculate and save a copy.")
    saved_warnings = [str(row[1]) for row in parameters_sheet if row[2]=="check"]
    warnings.extend(saved_warnings)

    def evidence(row):
        return citation(row[1], row[2], row[3], row[4], row[5])

    entities_sheet = sheets["Entities"]
    entities = {r[0]: dict(evidence(r), row=i) for i, r in enumerate(entities_sheet[5:12], 6) if r[0]}
    purposes = {int(r[0]): dict(citation(r[1], r[2], r[3], r[4], r[6]), row=i)
                for i, r in enumerate(entities_sheet[15:19], 16)}
    country = entities_sheet[5][1]
    if not country:
        raise ValueError(f"{name}: enter the home country code in Entities!B6.")
    country = str(country).strip().upper()
    parent, parent_country = entities_sheet[6][1], entities_sheet[7][1]
    shared_sheet = sheets["Shared inputs"]
    shared = {r[0].split(":")[0]: num(r[1]) for r in shared_sheet[5:15]}
    rates = {}
    for r in shared_sheet[17:25]:
        if r[0]:
            code = str(r[0]).strip().upper()
            if code in rates:
                raise ValueError(f"{name}: duplicate country rate {code} on Shared inputs.")
            rates[code] = num(r[1])
    sources = []
    for r in sheets["Sources"][5:]:
        if r[0]:
            sources.append(dict(zip(("doc_id", "issuer", "type", "year", "url", "note"), r)))
    if len({s["doc_id"] for s in sources}) != len(sources):
        raise ValueError(f"{name}: duplicate document identifiers on Sources.")
    tax = sheets["Tax paid"][5]
    tax_paid = scenarios(lambda x, y: x*y, tax[5], AMOUNT_SCALE.get(tax[6]))
    if publication and tax[5] not in ("NOT_FOUND",None,"") and (tax_paid is None or tax_paid<0):
        warnings.append("Tax paid!F6:G6: expected a nonnegative amount and a valid monetary scale; domestic tax unavailable.")
        tax_paid=None
    stake = divide(val("stake"), 100)
    if stake is not None and not 0 <= stake <= 1:
        record = selected["stake",None,2025]
        issue(f"Values!L{record['row']}: parent's stake must be between 0 and 100 percent.")
        record["value"], stake = None, None

    positions = {}
    terms = {(r[0], r[1]): dict(citation(r[7], r[8], r[9], r[10], r[12]), row=i)
             for i, r in enumerate(sheets["Terms"][5:], 6) if r[0]}
    pairs = {}
    for row_number, r in enumerate(sheets["Positions"][5:], 6):
        pid, lender, cp_country, direction = r[:4]
        if not lender and not direction and not cp_country:
            continue
        if not lender or direction not in ("owed to the group", "owed by the group"):
            raise ValueError(f"{name}: incomplete counterparty or direction for {pid}.")
        pair = (str(lender).strip().casefold(), direction, str(cp_country or "").strip().upper())
        if pid in positions:
            raise ValueError(f"{name}: duplicate position ID {pid} in Positions!A{row_number}.")
        # Section 4 uses one position per counterparty and direction. The
        # workbook alone cannot tell us whether repeated balances overlap.
        location = f"Positions!B{row_number}:D{row_number} ({pid})"
        if pair in pairs:
            raise ValueError(f"{name}: {location} repeats the counterparty, country and direction "
                             f"in {pairs[pair]}. Check for overlap and report each balance and "
                             "interest amount once under one position.")
        pairs[pair] = location
        loan = direction == "owed to the group"
        bal = {y: val("pos_end", y, pid) for y in YEARS}
        for year,value in bal.items():
            if value is not None and value < 0:
                record=selected["pos_end",pid,year]
                issue(f"Values!L{record['row']}: negative {year} year-end balance for {pid}; balance unavailable.")
                record["value"],bal[year]=None,None
        interest = val("int_group", 2025, pid)
        if interest is not None and ((loan and interest > 0) or (not loan and interest < 0)):
            record=selected["int_group",pid,2025]
            issue(f"Values!L{record['row']} for {pid}: paid interest must be negative and received interest positive.")
            record["value"],interest=None,None
        cp_country = str(cp_country).strip().upper() if cp_country else None
        positions[pid] = dict(id=pid, name=lender, named=not str(lender).casefold().startswith(("not named", "not_found")),
                              country=cp_country, direction="loan" if loan else "deposit",
                              booking_entity=r[5], included_in_cash=r[4], note=r[8], joint=r[9],
                              balance=bal, average=scenarios(lambda a,b: (a+b)/2, bal[2024], bal[2025]),
                              interest=None if interest is None else abs(interest),
                              interest_basis="reported" if interest is not None else (
                                  "not found" if selected.get(("int_group", pid, 2025), {}).get("printed") == "NOT_FOUND"
                                  else "not entered"),
                              terms={term: terms.get((pid, term), {}) for term in
                                     ("rate", "maturity", "ending_early", "sale")}, country_rate=rates.get(cp_country))
    orphans = {item for (var,item,y), row in selected.items()
               if var in ("pos_end","int_group") and num(row["printed"]) is not None
               and row["printed"] != 0 and item not in positions}
    if orphans:
        raise ValueError(f"{name}: selected financial amounts reference undefined positions: {sorted(orphans)}.")
    split_interest(positions, name, warnings)

    # Guard the workbook's sums: a missing amount for an active position can be
    # absorbed as zero by SUMIFS. Do not publish a partial total as a company total.
    for year in YEARS:
        for kind, symbol in (("loan", "S"), ("deposit", "C")):
            balances = [p["balance"][year] for p in positions.values() if p["direction"] == kind]
            if None in balances:
                annual[year][symbol] = None
                warnings.append(f"{year}: {symbol} unavailable because at least one {kind} balance is missing.")
            elif balances and not empty_caches and not math.isclose(sum(balances), num(annual[year][symbol]) or 0, abs_tol=1e-6):
                column=chr(ord("C")+year-2021)
                row=12 if kind=="loan" else 13
                issue(f"Parameters!{column}{row}: the {year} {kind} balances disagree with Parameters {symbol}; recalculate.")
    for y in YEARS:
        year = annual[y]
        if val("cash_end", y) is None:
            year["cash"] = None
        if year["S"] is None or year["C"] is None:
            year["N"] = None
        if (val("debt_external", y) is None or year["cash"] is None or year["N"] is None
                or any(p["direction"] == "deposit" and p["included_in_cash"] not in ("Y", "N")
                       for p in positions.values())):
            year["NFD"] = None
            year["ND/EBITDA"] = None
        if y >= 2022:
            if val("ebitda", y) is None and (val("ebit", y) is None or val("da", y) is None):
                year["EBITDA"] = None
                year["ND/EBITDA"] = None
            if val("dividends_paid", y) is None or val("buybacks", y) is None:
                year["payout"] = None
            if val("capex", y) is None or val("acquisitions", y) is None:
                year["invest"] = None
            if val("int_expense_total", y) is None or val("int_income_total", y) is None:
                year.update(netInt=None, usable=None)
            if year["N"] is None or annual[y-1]["N"] is None:
                year.update(dN=None, label=None)
    # A missing input must not turn a year into P/I/M/U when Excel's SUM
    # treated another year's missing payout or investment as zero.
    complete_excess = all(annual[y][k] is not None for y in range(2022,2026) for k in ("invest","payout"))
    for y in range(2022,2026):
        year = annual[y]
        if year["label"] not in ("R", None):
            if year["EBITDA"] is None or year["cash"] is None or annual[y-1]["cash"] is None:
                year["label"] = None
            elif not complete_excess and year["label"] != "F":
                year["label"] = None
    # Direct identities catch stale summary caches after the underlying cells
    # were changed. The workbook remains the source of the classification and
    # the assessment parameters.
    for y in YEARS:
        for var, symbol in (("net_income","NI"), ("eps","eps"), ("cash_end","cash"),
                            ("cur_tax","curTax"), ("ebitda","EBITDA")):
            raw = val(var,y)
            summary = annual[y][symbol]
            if not empty_caches and raw is not None and (num(summary) is None or not math.isclose(raw, summary, rel_tol=1e-10, abs_tol=1e-8)):
                column=chr(ord("C")+y-2021)
                row={"NI":7,"eps":6,"cash":11,"curTax":32,"EBITDA":10}[symbol]
                issue(f"Parameters!{column}{row}: {var} and Parameters {symbol} disagree in {y}; recalculate and save.")
    if any(shared.get(k) is None for k in ("rf", "mrp", "beta")):
        parameters["r"] = None
    else:
        capm = shared["rf"] + shared["beta"] * shared["mrp"]
        if not empty_caches and (num(parameters["r"]) is None or not math.isclose(capm,parameters["r"],abs_tol=1e-9)):
            issue("Parameters!C37: Parameters r disagrees with the saved shared inputs; recalculate and save.")
    if publication:
        # Validate cached annual identities against the common workbook-based
        # calculation. Keep healthy caches; discard dependent Excel results if
        # an input is malformed or an aggregate no longer follows its inputs.
        from legacy_company import _annual
        for pid,p in positions.items():
            history = {}
            for year in YEARS:
                signed = val("int_group",year,pid)
                if signed is not None and (signed>0 if p["direction"]=="loan" else signed<0):
                    record=selected["int_group",pid,year]
                    issue(f"Values!L{record['row']}: {year} interest sign conflicts with Positions for {pid}.")
                    record["value"],signed=None,None
                history[year]=signed
            history[2025]=p["interest"]
            p["historical_interest"]=history
        rebuilt_annual = _annual(selected,list(positions.values()),purposes,shared)
        rebuilt_parameters = publication_parameters(rebuilt_annual,shared,val)
        annual_rows = {r[0]:i for i,r in enumerate(parameters_sheet[5:33],6)}
        for year in range(2022,2026):
            for key,expected in rebuilt_annual[year].items():
                if empty_caches or key not in annual_rows or not _different_cache(annual[year].get(key),expected):
                    continue
                cell = chr(ord("C")+year-2021)+str(annual_rows[key])
                issue(f"Parameters!{cell}: cached {key} for {year} is missing or disagrees with the submitted inputs.")
        parameter_rows = {r[0]:i for i,r in enumerate(parameters_sheet[35:58],36)}
        for key,expected in rebuilt_parameters.items():
            if not empty_caches and key in parameter_rows and _different_cache(parameters.get(key),expected):
                issue(f"Parameters!C{parameter_rows[key]}: cached {key} is missing or disagrees with the submitted inputs.")
        if repaired:
            for year,record in rebuilt_annual.items():
                annual[year] = {key:record.get(key) for key in annual[year]}
            # Unsupported optional teaching-only extensions have no validated
            # cache in recovery mode. Core assessed symbols retain known values.
            parameters={key:rebuilt_parameters.get(key) for key in parameters}
            parameters.update(rebuilt_parameters)
            warnings=[w for w in warnings if w not in saved_warnings or not w.startswith("validity:")]
            if parameters["y"] is not None and parameters["r"] is not None and parameters["y"]>=parameters["r"]:
                warnings.append("validity: the earnings yield is at least the cost of equity.")
            profits=[annual[y]["NI"] for y in range(2022,2026)]
            if None not in profits and profits[3]<sum(profits[:3])/6:
                warnings.append("validity: 2025 net income is below half the 2022–2024 average.")
            contract=str(entities_sheet[8][1] or "").strip().casefold()
            if re.search(r"domination|beherrsch",contract) and not contract.startswith(("none","no ")):
                warnings.append("validity: the submission identifies a domination agreement.")
    if annual[2025]["NFD"] is None:
        parameters.update(NFD25=None, rU=None)
    if any(val("net_income", y) is None for y in range(2022, 2026)):
        warnings.append("At least one net income is missing; the growth validity test is incomplete.")
    deduction = annual[2025]["usable"]
    tau = shared.get("tau_I")
    if (tau is None or shared.get("limit_ratio") is None or shared.get("limit_threshold") is None
            or annual[2025]["curTax"] is None or annual[2025]["netInt"] is None
            or (annual[2025]["EBITDA"] is None and annual[2025]["netInt"] > shared["limit_threshold"])):
        tax_rate = None
    elif deduction == "usable":
        tax_rate = [tau, tau]
    elif deduction == "doubtful":
        tax_rate = [0, tau]
    else:
        tax_rate = None
    c = dict(path=str(path), name=name, country=country, currency=str(currency).upper(), year=2025,
             parent=parent, parent_country=parent_country, stake=stake, annual=annual,
             shared=shared, country_rates=rates, parameters=parameters, tax_rate=tax_rate,
             values=list(selected.values()), entities=entities, purposes=purposes, sources=sources,
             tax_paid=tax_paid, tax_paid_source=citation(tax_paid, tax[7], tax[8], tax[9], tax[11]),
             positions=list(positions.values()), warnings=warnings, version=version.group(1))
    tax_positions(c, entities_sheet[9][1], entities_sheet[10][1], entities_sheet[11][1], selected)
    for pos in c["positions"]:
        if pos["direction"] == "loan":
            pos["tax_home"], pos["tax_counterparty"] = pos["home_tax_reduction"], pos["counterparty_tax"]
        else:
            pos["tax_home"], pos["tax_counterparty"] = pos["home_tax_collected"], pos["foreign_tax_reduced"]
    compare_results(c, result_rows)
    return c


def stated_fixed_rate(text):
    # A numerical spread on top of a reference rate is insufficient to identify
    # a fixed coupon. Accept only an explicit single annual percentage.
    # D-159: If multiple rates are stated (e.g., before and after swaps), use the first one.
    if text is None:
        return None
    text = str(text)
    # Try full match first (exact match)
    match = re.fullmatch(r"\s*(?:fixed\s+)?(\d+(?:[.,]\d+)?)\s*%\s*"
                         r"(?:(?:per (?:year|annum)|a year|p\.a\.|annual(?:ly)?)\s*)?"
                         r"(?:[,;–-]?\s*fixed)?\s*\.?", text, re.I)
    if match:
        return float(match.group(1).replace(",", ".")) / 100
    # D-159: If no full match, search for the first rate in the text
    # Look for patterns like "4.0%" or "4%" before and after swaps
    rate_match = re.search(r"(\d+(?:[.,]\d+)?)\s*%", text, re.I)
    if rate_match:
        return float(rate_match.group(1).replace(",", ".")) / 100
    return None


def split_interest(positions, name, warnings):
    # 2. First give positions with a stated fixed coupon their coupon times
    # average balance. Allocate the remaining joint interest by average balance.
    # Record the reporting row, the method and the common total for each member.
    groups = {}
    membership = {}
    for pid, p in positions.items():
        if not p["joint"]:
            continue
        ids = frozenset([pid] + re.findall(r"\bP[1-6]\b", str(p["joint"]).upper()))
        if len(ids) < 2 or not ids <= positions.keys():
            raise ValueError(f"{name}, {pid}: check the position IDs sharing interest on Positions.")
        if len({positions[i]["direction"] for i in ids}) > 1:
            raise ValueError(f"{name}, {pid}: joint paid and received interest needs separate totals.")
        for i in ids:
            if i in membership and membership[i] != ids:
                raise ValueError(f"{name}: position {i} belongs to overlapping interest totals.")
            membership[i] = ids
        groups[ids] = True
    for ids in groups:
        members = [positions[i] for i in sorted(ids)]
        reported = [p for p in members if p["interest"] is not None]
        if len(reported) > 1:
            raise ValueError(f"{name}, {sorted(ids)}: multiple interest rows contain a joint total.")
        amount = reported[0]["interest"] if reported else None
        for p in members:
            p.update(interest=None, interest_basis="joint interest, allocation unavailable",
                     joint_total=amount, joint_ids=sorted(ids))
        if amount is None or any(p["average"] is None for p in members):
            warnings.append(f"Joint interest for {', '.join(sorted(ids))} lacks a total or an average balance.")
            continue
        known, other = [], []
        for p in members:
            coupon = stated_fixed_rate(p["terms"]["rate"].get("value"))
            if coupon is None:
                other.append(p)
            else:
                known.append((p, coupon * p["average"]))
        residual = amount - sum(v for _, v in known)
        if residual < -1e-6 or (not other and abs(residual) > 1e-6):
            warnings.append(f"Fixed coupons and average balances for {', '.join(sorted(ids))} disagree with joint interest.")
            continue
        for p, estimate in known:
            p.update(interest=estimate, interest_basis="estimated: fixed rate times average balance")
        weight = sum(p["average"] for p in other)
        for p in other:
            if len(other) == 1:
                p.update(interest=max(0, residual), interest_basis="estimated: remainder of reported joint interest")
            elif weight:
                p.update(interest=max(0, residual) * p["average"] / weight,
                         interest_basis="estimated: remainder allocated by average balances")
    for p in positions.values():
        if not p.get("joint_ids") and p["interest"] is None:
            coupon = stated_fixed_rate(p["terms"]["rate"].get("value"))
            estimate = scenarios(lambda x, y: x*y, coupon, p["average"])
            if estimate is not None:
                p.update(interest=estimate, interest_basis="estimated: fixed rate times average balance")
        p["rate"] = divide(p["interest"], p["average"])


def tax_positions(c, c1_name, c1_country, c1_owner, selected):
    # 3. Use C1's accounts only for C1 and only if the underlying figures exist.
    # The domestic and other foreign counterparty rules follow the specification's
    # concluding decisions for review. Actual tax uses the full interest amount;
    # only the break-even equation multiplies that tax by the group's ownership.
    param, shared, tax_rate = c["parameters"], c["shared"], c["tax_rate"]
    c1_rows = [selected.get((v, "C1", 2025), {}) for v in
               ("cp_int_income", "cp_int_expense", "cp_pbt", "cp_particip", "cp_tax")]
    has_accounts = all(num(r.get("value")) is not None for r in c1_rows) and shared.get("min_tax") is not None
    # D-156: check if lender's accounts combine lines (some C1 values exist but cp_int_income/cp_particip are NOT_FOUND)
    has_c1_values = any(num(r.get("value")) is not None for r in c1_rows)
    c1_int_particip_missing = (num(selected.get(("cp_int_income", "C1", 2025), {}).get("value")) is None and
                                num(selected.get(("cp_particip", "C1", 2025), {}).get("value")) is None)
    register = {r["doc_id"]: r for r in c["sources"]}
    funding_documents = [register.get(r.get("doc_id"), {}) for r in c1_rows]
    loan_positions = [p for p in c["positions"] if p["direction"] == "loan"
                      and p["balance"].get(2025) not in (0, None)]
    
    # D-152 and D-155 c: C1 identification logic
    # 1. First try to find a loan that matches the C1 name (and country if provided) from Entities
    # 2. If no match, fall back to largest group loan from abroad
    # 3. If still no match, fall back to largest group loan overall
    # 4. Issue warning if we had to fall back
    
    c1_position = None
    c1_matches = []
    fallback_used = False
    
    if loan_positions:
        # Step 1: Try to find exact match with C1 name and country from Entities
        name_matches = [p["id"] for p in loan_positions 
                       if same_name(c1_name, p["name"]) and (not c1_country or same_name(c1_country, p["country"]))]
        
        if name_matches:
            # Found exact match - use that position as C1
            c1_position = next(p for p in loan_positions if p["id"] in name_matches)
            c1_matches = name_matches
            # Check if this is actually the largest loan from abroad - if not, warn
            def loan_amount(p):
                return num(p["balance"].get(2025)) or 0
            
            sorted_foreign_loans = sorted([p for p in loan_positions if p["country"] and p["country"] != c["country"]], 
                                        key=loan_amount, reverse=True)
            largest_foreign = sorted_foreign_loans[0] if sorted_foreign_loans else None
            
            if largest_foreign and largest_foreign["id"] != c1_position["id"]:
                # Matched by name but it's not the largest foreign loan
                c["warnings"].append("C1 matches a position by name but it is not the largest loan from abroad.")
        else:
            # Step 2: No name match, fall back to largest loan from abroad
            def loan_amount(p):
                return num(p["balance"].get(2025)) or 0
            
            sorted_foreign_loans = sorted([p for p in loan_positions if p["country"] and p["country"] != c["country"]], 
                                        key=loan_amount, reverse=True)
            if sorted_foreign_loans:
                c1_position = sorted_foreign_loans[0]
                c1_matches = [c1_position["id"]]
                fallback_used = True
            else:
                # Step 3: No foreign loans, use largest loan overall
                sorted_all_loans = sorted(loan_positions, key=loan_amount, reverse=True)
                if sorted_all_loans:
                    c1_position = sorted_all_loans[0]
                    c1_matches = [c1_position["id"]]
                    fallback_used = True
        
        if fallback_used:
            c["warnings"].append("C1 parameters do not match any loan; using the largest group loan from abroad instead.")
    
    if c1_position and not c1_matches:
        c1_matches = [c1_position["id"]]
    if len(c1_matches) > 1:
        raise ValueError(f"{c['name']}: C1 matches multiple positions; verify its country and name.")
    if loan_positions and not c1_matches:
        c["warnings"].append("C1 does not match a loan in Positions; lender account figures cannot be assigned.")
    # A fallback selects a loan, not the accounts or ownership of its lender.
    # An unambiguous issuer match can still establish whose accounts these are
    # when the lender name in Entities was missing (D-155).
    if c1_position:
        # Section 3.1 also permits a named head of the lender's tax group.
        # A note about the borrower alone cannot establish that relationship.
        note = next((str(e.get("note") or "") for e in c["entities"].values() if e["row"] == 10), "")
        def supports_lender(doc):
            issuer = str(doc.get("issuer") or "").strip()
            if not issuer or doc.get("type") not in ("FS", "CPA"):
                return False
            if same_name(issuer, c1_position["name"]):
                return True
            return not fallback_used and re.search(
                r"(?:tax group headed by|head of (?:the )?tax group[: ]+)\s*" + re.escape(issuer) + r"(?=$|[\s,;.])",
                note, re.I)

        used_docs = [d for r, d in zip(c1_rows, funding_documents) if num(r.get("value")) is not None]
        issuer_match = all(supports_lender(d) for d in used_docs)
        if fallback_used:
            c1_owner = None
        if has_c1_values and (not issuer_match or (fallback_used and c1_country and
                                                   not same_name(c1_country, c1_position["country"]))):
            c["warnings"].append(
                f"{c1_position['id']}: C1 accounts cannot be attributed to the selected lender. "
                "Check Entities!B10:B12, Positions and the issuers in Sources.")
            has_accounts = has_c1_values = False
            c1_position["account_conflict"] = True
            for key in ("theta", "tauL", "tauR", "rL", "rB"):
                param[key] = None
    for p in c["positions"]:
        p.update(is_c1=p["id"] in c1_matches,
                 lender_tax=None, break_even=None, outcome="unknown", lender_tax_basis=None,
                 home_tax_reduction=None, counterparty_tax=None,
                 has_funding_inputs=False, funding_from_lender_accounts=False)
        if p["direction"] == "deposit":
            p["home_tax_collected"] = scenarios(lambda x,y: x*y, p["interest"], shared.get("tau_B"))
            p["foreign_tax_reduced"] = scenarios(lambda x,y: x*y, p["interest"], p["country_rate"])
            continue
        
        # D-152: home_tax_reduction is computed for all loans
        p["home_tax_reduction"] = scenarios(lambda x,y: x*y, p["interest"], tax_rate)
        
        country_rate = p["country_rate"]
        
        # D-152: Only C1 gets the break-even stake test and counterparty tax computation
        if p["is_c1"] and p["named"] and has_accounts and num(param["tauR"]) is not None:
            lender_income = num(c1_rows[0].get("value"))
            if p.get("interest_basis") == "reported" and lender_income is not None and num(p.get("interest")) is not None and p["interest"] > lender_income:
                currency = c["currency"]
                c["warnings"].append(
                    f"{p['id']}: annual interest paid on this loan ({currency} {p['interest']/1000:g}m) "
                    f"exceeds the lender's recorded total interest income ({currency} {lender_income/1000:g}m). "
                    "Check the period and scope of the two entries.")
            own_accounts = all(same_name(d.get("issuer"), p["name"]) and
                               d.get("type") in ("FS", "CPA") for d in funding_documents)
            if own_accounts:
                basis = "C1 own accounts"
            else:
                citations = sorted({str(r.get("doc_id") or "unidentified document") +
                                    " (issuer: " + str(d.get("issuer") or "not entered") + ")"
                                    for r,d in zip(c1_rows, funding_documents)})
                basis = "Lender figures recorded in " + ", ".join(citations)
                if any(same_name(d.get("issuer"), c["name"]) for d in funding_documents):
                    c["warnings"].append(f"{p['id']}: lender figures cite a document issued by the borrower.")
            p.update(lender_tax=bounds(param["tauR"]), lender_tax_basis=basis,
                     has_funding_inputs=True, funding_from_lender_accounts=own_accounts)
        elif p["is_c1"]:
            # D-152: C1 loans without accounts should still be tested
            # D-156: when lender's accounts combine lines, use different lender_tax
            # D-137: a C1 in the home country without public accounts is treated like one abroad
            # Use available information to estimate lender_tax
            # D-156 applies when: has_c1_values is True, c1_int_particip_missing is True, and has_accounts is False
            d156_applies = has_c1_values and c1_int_particip_missing and not has_accounts
            # D-137: treat domestic C1 without accounts like foreign
            treat_as_foreign = not has_accounts
            
            if p["country"] == c["country"] and not treat_as_foreign:
                # Domestic lender with accounts
                if d156_applies and param.get("tauL") is not None:
                    # D-156: lender's accounts combine lines
                    p.update(lender_tax=param["tauL"], lender_tax_basis="D-156: lender's accounts combine lines")
                else:
                    p.update(lender_tax=bounds(shared.get("tau_B")), lender_tax_basis="home statutory rate assumed")
            else:
                # Foreign lender or domestic C1 without accounts (D-137)
                # For domestic C1 without accounts, use home statutory rate as country_rate
                if p["country"] == c["country"] and treat_as_foreign:
                    country_rate = shared.get("tau_B")
                else:
                    country_rate = p["country_rate"]
                if d156_applies and param.get("tauL") is not None:
                    # D-156: lender's accounts combine lines
                    # tauL = [min_tax, statutory_rate], use min_tax for low, country_rate for high
                    min_tax = shared.get("min_tax")
                    if min_tax is not None and country_rate is not None:
                        p.update(lender_tax=[min_tax, country_rate], lender_tax_basis="D-156: lender's accounts combine lines")
                    elif country_rate is not None:
                        p.update(lender_tax=[0, country_rate], lender_tax_basis="counterparty country statutory rate")
                    else:
                        p["lender_tax_basis"] = "counterparty country rate unavailable"
                elif country_rate is not None:
                    p.update(lender_tax=[0, country_rate], lender_tax_basis="counterparty country statutory rate")
                else:
                    p["lender_tax_basis"] = "counterparty country rate unavailable"
        else:
            # D-152: For non-C1 loans, don't compute lender_tax, break_even, counterparty_tax, or outcome
            # They remain as initialized (None, None, None, "not tested")
            p["lender_tax_basis"] = "not tested: only C1's loan is tested"
            p["outcome"] = "not tested"
        owner = str(c1_owner or "") if p["is_c1"] else str(p["note"] or "")
        share_match = re.search(r"(\d+(?:[.,]\d+)?)\s*%", owner) if p["is_c1"] or "own" in owner.lower() else None
        if same_name(p["name"], c["parent"]) or re.search(r"wholly owned|owned in full", owner, re.I):
            ownership, basis = 1, "parent or wholly owned"
        elif share_match:
            ownership = float(share_match.group(1).replace(",", ".")) / 100
            if not 0 <= ownership <= 1:
                raise ValueError(f"{c['name']}, {p['id']}: ownership percentage is outside 0–100.")
            basis = "ownership stated in workbook"
        else:
            ownership, basis = 1, "100% assumed; ownership share not stated"
        p.update(owner_share=ownership, owner_share_basis=basis)
        p["no_deduction_scenario"] = bool(tax_rate and tax_rate[0] == 0)
        
        # D-152: Only compute these for C1
        if p["is_c1"]:
            p["counterparty_tax"] = scenarios(lambda x,y: x*y, p["interest"], p["lender_tax"])
            p["break_even_if_deductible"] = bounds(scenarios(
                lambda t, r: ownership*r/t, tax_rate[1] if tax_rate else None, p["lender_tax"]))
            p["break_even_note"] = None
            if tax_rate and tax_rate[0] > 0:
                p["break_even"] = p["break_even_if_deductible"]
            elif tax_rate:
                p["break_even_note"] = ("With no deduction, no stake generates a net tax saving. "
                                        "The stake conditional on a usable deduction is shown separately.")
            net = bounds(scenarios(lambda t, r, s: s*t - ownership*r, tax_rate, p["lender_tax"], c["stake"]))
            if net:
                if net[0] > 1e-12:
                    p["outcome"] = "above"
                elif net[1] < -1e-12:
                    p["outcome"] = "below"
                elif max(abs(net[0]), abs(net[1])) <= 1e-12:
                    p["outcome"] = "equal"


def compare_results(c, rows):
    # 4. Use the latest P/M and I/M years. Monetary source values stay in
    # thousands. Mixed percent conventions on the supplied answer sheet follow
    # its actual entries: A5 and D2 in percent, B9 in points, C2/C3/D5 fractions.
    # Keep these comparison units explicit and calculate the team's signed gap.
    a, p, tax = c["annual"], c["parameters"], c["tax_rate"]
    now, prev = a[2025], a[2024]
    stake, shared = c["stake"], c["shared"]
    loans = [x for x in c["positions"] if x["direction"] == "loan"]
    deposits = [x for x in c["positions"] if x["direction"] == "deposit"]
    c1 = next((x for x in loans if x["is_c1"]), {})
    payout_year = max((y for y in range(2022, 2026) if a[y]["label"] in ("P", "M")), default=None)
    inv_year = max((y for y in range(2022, 2026) if a[y]["label"] in ("I", "M")), default=None)
    c["growth_screen"] = [s for s in c["warnings"] if s.startswith("validity:")]
    historical_ni = [num(a[y]["NI"]) for y in range(2022, 2026)]
    if (None in historical_ni or num(p["y"]) is None or num(p["r"]) is None
            or num(shared.get("price")) in (0, None) or num(now.get("eps")) is None):
        c["growth_screen"].append("Growth inputs incomplete.")
    markup = None if c["growth_screen"] else num(p["PE·GROCO"])
    r = dict.fromkeys(RESULT_CODES)
    r["A1"] = scenarios(lambda e, m: e*m, now["eps"], markup)
    r["A2"] = payout_year
    r["A4"] = divide(now["S"], now["EBITDA"])
    if payout_year:
        payout = a[payout_year]
        prior = a[payout_year-1]
        rate = payout["rX"]
        if (num(payout["S"]) is not None and num(prior["S"]) is not None
                and payout["S"] <= prior["S"] and num(payout["C"]) is not None
                and num(prior["C"]) is not None and payout["C"] < prior["C"]):
            rate = payout["rC"]
        r["A3"] = payout["dN"]
        # D-155: A5 should be in decimals, not percent
        r["A5"] = scenarios(lambda x: x, rate)
        r["A6"] = scenarios(lambda x: x, tax)
        r["A7"] = scenarios(lambda t, x, m: t-(1-t)*x*m, tax, rate, markup)
    if loans:
        r["B1"] = scenarios(lambda x: x, c1.get("break_even"))
        r["B2"] = stake
        r["B3"] = {"above": 1, "below": 0, "equal": 0}.get(c1.get("outcome"))
        # D-152: B4 = C1's counterparty_tax if C1's country differs from home country, otherwise empty
        if c1.get("country") and c1["country"] != c["country"] and c1.get("counterparty_tax") is not None:
            r["B4"] = c1["counterparty_tax"]
        else:
            r["B4"] = None
        rate = c1.get("rate")
        # A nonpositive denominator means no positive finite constrained
        # threshold; do not report a negative required stake.
        gain = scenarios(lambda t, x, m: t-(1-t)*x*m, tax, rate, markup)
        if bounds(gain) and bounds(gain)[0] > 0:
            r["B7"] = scenarios(lambda g, r, s: s*r/g, gain, c1.get("lender_tax"), c1.get("owner_share"))
        if payout_year:
            r["B8"] = scenarios(lambda g, r, w, s: g-w*r/s, gain, c1.get("lender_tax"), c1.get("owner_share"), stake)
        borrow = num(p.get("rB"))
        if borrow is None:
            own_rate = num(p.get("rL"))
            borrow = own_rate if own_rate is not None and 0 < own_rate <= 0.15 else num(p.get("rG"))
        # D-155: B9 should be in decimals, not percentage points
        r["B9"] = scenarios(lambda x, b: x-b, rate, borrow)
    r["B5"], r["B6"] = now["ND/EBITDA"], p["grpND"]
    r["C1"] = inv_year
    if inv_year:
        # The unlevering uses the 2025 balance sheet and financing rate,
        # as in the worked example. When the deduction is doubtful, pair each
        # tax scenario with its own rU; do not combine incompatible endpoints.
        def ru(t):
            if tax[0] == tax[1]:
                return num(p["rU"])
            return scenarios(lambda equity, debt, cost, rate: (equity*cost+(1-t)*debt*rate)/(equity+(1-t)*debt),
                             p["P"], p["NFD25"], p["r"], p["rX"])
        if tax:
            c2 = [scenarios(lambda u:(1-t)*u, ru(t)) for t in tax]
            c3 = [scenarios(lambda u,x,m:(1-t)*(x+(u-x)/(1+u*m)), ru(t), p["rX"], markup) for t in tax]
            for key, scenarios_at_tax in (("C2", c2), ("C3", c3)):
                if None not in scenarios_at_tax:
                    r[key] = (scenarios_at_tax[0] if scenarios_at_tax[0] == scenarios_at_tax[1]
                              else sorted(scenarios_at_tax))
    if loans:
        # Within-company interest on all loans (including domestic). A total
        # that is reported jointly is still usable even if no split is possible.
        joint_ids_seen = set()
        interests = []
        for loan in loans:
            joint = tuple(loan.get("joint_ids", []))
            if joint:
                if joint not in joint_ids_seen:
                    interests.append(loan["joint_total"])
                    joint_ids_seen.add(joint)
            else:
                interests.append(loan["interest"])
        r["D1"] = scenarios(lambda t,i:t*i, tax, total(interests))
        # D-155: D2 should be in decimals, not percent
        r["D2"] = scenarios(lambda amount,base:amount/base, r["D1"], c["tax_paid"])
    r["D3"] = divide(now["C"], now["EBITDA"])
    if loans or deposits:
        # D-155: D4 = (1 − τ*) × 1% × average of (loans + deposits) over 2024 and 2025
        # A direction with no positions contributes nothing. If a position
        # exists, both annual balances must be known, including an explicit zero.
        directions = [symbol for symbol, items in (("S", loans), ("C", deposits)) if items]
        total_2025 = total(now.get(k) for k in directions)
        total_2024 = total(prev.get(k) for k in directions)
        
        if total_2025 is not None and total_2024 is not None:
            r["D4"] = scenarios(lambda t,b1,b2:(1-t)*0.01*(b1+b2)/2, tax, total_2025, total_2024)
            r["D5"] = scenarios(lambda x,ni:x/ni, r["D4"], now["NI"])
        else:
            r["D4"] = None
            r["D5"] = None
    c["results"] = r
    # D-155: Units are decimals everywhere
    units = {"A5":"fraction", "B9":"fraction", "D2":"fraction",
             "C2":"fraction", "C3":"fraction", "D5":"fraction"}
    c["differences"] = []
    for row in rows:
        code, team = row[0], row[5]
        value = r[code]
        # v0.61 stores these three answers as percentages or percentage
        # points. The engine and the v0.62 template use decimal fractions.
        if c["version"] == "0.61" and code in ("A5", "B9", "D2") and num(team) is not None:
            team /= 100
        if row[4] == "no":
            status = "not applicable"
        elif value is None:
            status = "calculator unavailable"
        elif team in (None, ""):
            status = "team value missing"
        elif num(team) is None:
            status = "team entry is text; review"
        elif isinstance(value, list):
            status = "range; team supplied one value"
        elif math.isclose(team, value, rel_tol=1e-10, abs_tol=1e-10):
            status = "matches"
        else:
            status = "difference"
        gap = team - value if num(team) is not None and num(value) is not None else None
        c["differences"].append(dict(code=code, label=row[1], unit=units.get(code,row[6]),
                                     team=team, calculator=value, difference=gap, status=status))

