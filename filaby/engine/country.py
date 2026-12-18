"""Read the three FiLaby committee workbooks and prepare country and overview tables.

Inputs: read_company results, optional committee XLSX files, year-end FX when needed.
Outputs: country data in thousands of home currency, overview and country document sections.
1. Read committee submissions and compare the copies used by each company.
2. Sum position effects and count the disclosures found in the reports.
3. Build the country page and the overview from the same unrounded country results.
"""
import math
from pathlib import Path
import re
import unicodedata
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from openpyxl import load_workbook


TAX_PERCENT_LABEL = "% of the corporate income tax of the companies concerned"


# 1. Read only the template's committee input cells, not the teams' personal details.
def text(value):
    return "" if value is None else str(value).strip()


def code(value):
    value = text(value).upper()
    return value if re.fullmatch(r"[A-Z]{2}", value) else ""


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def words(value):
    normalized = unicodedata.normalize("NFKD", text(value).casefold())
    return " ".join(re.findall(r"[a-z0-9]+", normalized.encode("ascii", "ignore").decode()))


def firm_match(name, candidates):
    # The templates use short names. Require a unique, whole-word firm name.
    exact = [key for key in candidates if words(key) == words(name)]
    if len(exact) == 1:
        return exact[0]
    matches = [key for key in candidates if words(key) and " " + words(key) + " " in " " + words(name) + " "]
    if len(matches) > 1:
        raise ValueError(f"{name}: ambiguous committee firm names: {', '.join(matches)}")
    return matches[0] if matches else None


def read_committees(paths, *, publication=False):
    """Read an iterable of workbook paths. Role comes from the main sheet name."""
    data = {"files": {}, "risk_free": {}, "premium": None, "firms": {},
            "tax_de": {}, "corp_de": None, "tax_pl": None, "reference": {},
            "limits": {}, "minimum": None, "rates": {}, "publication": {}, "access": [], "access_first_rows": {}, "input_errors": []}
    for path in paths:
        book = load_workbook(path, data_only=True)
        try:
            roles = [role for role in ("Growth", "Lending", "Ownership") if role in book.sheetnames]
            if len(roles) != 1 or roles[0] in data["files"]:
                raise ValueError(f"{path}: expected exactly one submission for its committee")
            role = roles[0]
            data["files"][role] = str(path)
            s = book[role]
            def scalar(address):
                value = s[address].value
                if isinstance(value, str) and re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", value.strip()):
                    value = float(value.strip())
                return number(value)
            if role == "Growth":
                data["risk_free"] = {"EUR": scalar("C5"), "PLN": scalar("C6")}
                data["premium"] = scalar("C7")
                for row in range(11, 17):
                    firm = text(s[f"A{row}"].value)
                    if firm:
                        if firm in data["firms"]:
                            message = f"{Path(path).name}, Growth!A{row}: duplicate growth inputs for {firm}."
                            if not publication:
                                raise ValueError(message)
                            data["input_errors"].append(message)
                            data["firms"][firm] = {"beta": None, "price": None}
                            continue
                        data["firms"][firm] = {"beta": scalar(f"B{row}"), "price": scalar(f"D{row}")}
                first_access = 23
            elif role == "Lending":
                data["corp_de"], data["tax_pl"] = scalar("C5"), scalar("C8")
                for country, row in (("DE", 6), ("PL", 9)):
                    threshold = scalar(f"C{row+1}")
                    data["limits"][country] = {"limit_ratio": scalar(f"C{row}"),
                                               "limit_threshold": None if threshold is None else threshold / 1000}
                data["reference"] = {"EUR": scalar("C11"), "PLN": scalar("C12")}
                for row in range(17, 20):
                    firm = text(s[f"A{row}"].value)
                    if firm:
                        if firm in data["tax_de"]:
                            message = f"{Path(path).name}, Lending!A{row}: duplicate lending inputs for {firm}."
                            if not publication:
                                raise ValueError(message)
                            data["input_errors"].append(message)
                            data["tax_de"][firm] = {"tau_B": None, "tau_I": None}
                            continue
                        data["tax_de"][firm] = {"tau_B": scalar(f"D{row}"), "tau_I": scalar(f"L{row}")}
                first_access = 45
            else:
                data["minimum"] = scalar("C34")
                for row in range(21, 29):
                    country = code(text(s[f"A{row}"].value).split(" ")[0])
                    if country:
                        data["publication"][country] = text(s[f"B{row}"].value)
                headers = [i for i in range(45, s.max_row+1) if text(s[f"A{i}"].value).startswith("Access test:")]
                if len(headers) != 1:
                    raise ValueError(f"{path}: cannot locate the ownership access table")
                for row in range(38, headers[0]):
                    country = code(s[f"A{row}"].value)
                    if country:
                        if country in data["rates"]:
                            message = f"{Path(path).name}, Ownership!A{row}: duplicate statutory rate for {country}."
                            if not publication:
                                raise ValueError(message)
                            data["input_errors"].append(message)
                            data["rates"][country] = None
                            continue
                        data["rates"][country] = scalar(f"C{row}")
                first_access = headers[0]+2
            data["access_first_rows"][role] = first_access
            for row in range(first_access, s.max_row + 1):
                firm, date, route, result, note = [s.cell(row, col).value for col in (1, 2, 3, 5, 7)]
                if any(text(cell) for cell in (firm, date, route, result, note)):
                    data["access"].append({"firm": text(firm), "date": text(date), "route": text(route),
                                           "result": text(result), "publisher_venue": text(note), "committee": role})
        finally:
            book.close()
    # Ownership delegates the German comparator at a 400% multiplier and
    # Poland's national rate to Lending (Ownership!A38:B39).
    if data["rates"].get("PL") is None and data["tax_pl"] is not None:
        data["rates"]["PL"] = data["tax_pl"]
    if data["rates"].get("DE") is None and data["corp_de"] is not None:
        data["rates"]["DE"] = data["corp_de"] + 0.035 * 4
    return data


def committee_inputs(company, committees):
    name, home, currency = company["name"], company["country"], company["currency"]
    values = {}
    if "Growth" in committees["files"]:
        values.update(rf=committees["risk_free"].get(currency), mrp=committees["premium"])
        firm = firm_match(name, committees["firms"])
        values.update(committees["firms"].get(firm, {"beta": None, "price": None}))
    if "Ownership" in committees["files"]:
        values["min_tax"] = committees["minimum"]
    if "Lending" in committees["files"]:
        values["mm_rate"] = committees["reference"].get(currency)
        values.update(committees["limits"].get(home, {}))
        if home == "DE":
            firm = firm_match(name, committees["tax_de"])
            values.update(committees["tax_de"].get(firm, {"tau_B": None, "tau_I": None}))
        elif home == "PL":
            values.update(tau_B=committees["tax_pl"], tau_I=committees["tax_pl"])
    return values


def committee_checks(company, committees):
    """Return one discrepancy per numeric input. Blanks never stand for zero."""
    rows = []
    def compare(key, used, official):
        used = number(used)
        if used is not None and official is not None and math.isclose(used, official, rel_tol=1e-8, abs_tol=1e-10):
            return
        status = "committee input missing" if official is None else "missing in company" if used is None else "different"
        rows.append({"company": company["name"], "input": key, "status": status,
                     "company_value": used, "committee_value": official})
    for key, official in committee_inputs(company, committees).items():
        compare(key, company.get("shared_original", company["shared"]).get(key), official)
    if "Ownership" in committees["files"]:
        rates = company.get("country_rates_original", company.get("country_rates", {}))
        needed = set(rates) | {code(p.get("country")) for p in company["positions"]}
        for country in sorted(needed - {""}):
            compare(f"{country} statutory rate", rates.get(country), committees["rates"].get(country))
    return rows


# 2. Aggregate positions. Add unrounded values, retain both bounds of ranges,
# and add available company subtotals. A missing position invalidates that
# company's affected subtotal. If all relevant companies lack it, it stays missing.
def interval(value):
    if number(value) is not None:
        return (value, value)
    if isinstance(value, (tuple, list)) and len(value) == 2 and all(number(v) is not None for v in value):
        if value[0] > value[1]:
            raise ValueError(f"Reversed interval: {value}")
        return tuple(value)
    return None


def scaled(value, factor):
    bounds = interval(value)
    if bounds is None or number(factor) is None:
        return None
    return tuple(sorted(x * factor for x in bounds))


def add_ranges(values):
    """Sum the available company intervals. An empty eligible population has total zero."""
    items = list(values)
    bounds = [b for v in items if (b := interval(v)) is not None]
    if items and not bounds:
        return None
    return (sum(v[0] for v in bounds), sum(v[1] for v in bounds))


def _complete_sum(values):
    items = list(values)
    return None if not items or any(v is None for v in items) else sum(items)


def total(values):
    items = list(values)
    observed = [v for v in items if number(v) is not None]
    return None if items and not observed else sum(observed)


def _interest_tax(rate, interest):
    # A recorded zero on either factor establishes zero tax independently.
    if interest == 0 or interval(rate) == (0, 0):
        return (0, 0)
    return scaled(rate, interest)


def ratio(num, den):
    return None if number(num) is None or number(den) is None or den <= 0 else num / den


COUNTRIES = {"DE": "Germany", "ES": "Spain", "PL": "Poland", "FR": "France",
             "LU": "Luxembourg", "NL": "Netherlands", "BE": "Belgium", "HU": "Hungary",
             "US": "United States", "IE": "Ireland", "AT": "Austria", "CH": "Switzerland"}
HOME_CURRENCY = {"DE": "EUR", "PL": "PLN", "ES": "EUR"}


def _term(position, key):
    record = position["terms"].get(key)
    value = record.get("value") if isinstance(record, dict) else record
    if not text(value):
        return "missing"
    if text(value).upper() == "NOT_FOUND":
        return "not found"
    return "stated"


def country_not_disclosed(position):
    """Positions column I can explicitly explain a blank country in column C."""
    note = text(position.get("note")).casefold()
    return bool(re.search(r"countr(?:y|ies) (?:(?:is|are) )?not (?:given|stated|disclosed|reported)\b", note))


def _disclosures(company, position):
    """The unit counted is a company, group counterparty and direction."""
    p = position
    annual_amounts = [p["balance"].get(year) for year in range(2022, 2026)]
    basis = text(p.get("interest_basis")).casefold()
    joint = p.get("joint") or p.get("joint_ids") or p.get("combined")
    if joint or any(word in basis for word in ("joint", "combined", "together", "split", "residual", "allocated")):
        interest = "partly"
    elif number(p.get("interest")) is not None and ("report" in basis or basis == "direct"):
        interest = "stated"
    elif number(p.get("interest")) is not None:
        interest = "estimated"
    elif basis == "not found":
        interest = "not found"
    else:
        interest = "missing"
    early = [_term(p, k) for k in ("ending_early", "sale")]
    out = {"name": "stated" if p.get("named") else "not found",
           "country": "stated" if code(p.get("country")) else "not found" if country_not_disclosed(p) else "missing",
           "amount": "stated" if all(number(x) is not None for x in annual_amounts)
                     else "partly" if any(number(x) is not None for x in annual_amounts) else "missing",
           "interest": interest, "rate": _term(p, "rate"), "maturity": _term(p, "maturity"),
           "early": "stated" if "stated" in early else "missing" if "missing" in early else "not found"}
    if p["direction"] == "loan":
        annual = company["annual"].get(2025, {})
        usable = annual.get("usable")
        out["deduction"] = "stated" if number(usable) is not None or text(usable).lower() in ("yes", "no", "usable", "doubtful", "saves tax", "may not save tax", "saves_tax", "may_not_save_tax") else "missing"
        out["stake"] = "stated" if number(company.get("stake")) is not None else "missing"
        funding_basis = text(p.get("lender_tax_basis") or p.get("lender_basis") or p.get("funding_basis") or p.get("tax_basis")).casefold()
        # The domestic comparator may refer to published own accounts in the
        # Positions note. A statutory rate by itself is no evidence about funding.
        own_accounts = "accounts" in funding_basis and not any(w in funding_basis for w in ("missing", "unknown", "not found", "no accounts"))
        noted_accounts = "own accounts at" in text(p.get("note")).casefold()
        out["funding"] = "stated" if p.get("has_funding_inputs") or own_accounts or noted_accounts else "not found" if not p.get("named") else "missing"
        prev, end = p["balance"].get(2024), p["balance"].get(2025)
        if number(end) is not None and number(prev) is not None and end > prev:
            record = company.get("purposes", {}).get(2025, {})
            purpose = text(record.get("value") if isinstance(record, dict) else record).lower()
            out["purpose"] = ("not found" if purpose in ("none stated", "not_found") else "stated" if purpose else "missing")
    return out


def _tax_interest(company, position):
    """Deduct the contractual interest when the reported interest includes home-country hedges."""
    recs = [r for r in company.get("values", []) if r.get("var") == "int_group" and
            r.get("item") == position["id"] and r.get("year") == 2025]
    note = " ".join(text(r.get("note")) for r in recs).casefold()
    if not re.search(r"\b(?:hedg\w*|swap\w*)\b", note):
        return number(position.get("interest")), False, ""
    if re.search(r"\b(?:no|excluding|without)\s+(?:domestic\s+)?(?:swap|hedg)", note):
        return number(position.get("interest")), False, ""
    home = company["country"]
    home_words = [home.casefold(), COUNTRIES.get(home, home).casefold(), "domestic", "home country"]
    if not any(re.search(r"\b" + re.escape(w) + r"\b", note) for w in home_words):
        return None, True, "Hedging is mentioned; the booking country and interest attributable to the foreign counterparty need review."
    from company import stated_fixed_rate
    rate = stated_fixed_rate(position.get("terms", {}).get("rate", {}).get("value"))
    balance = number(position.get("average"))
    if rate is None or balance is None:
        return None, True, "Reported interest includes home-country hedging; the contractual interest could not be separated."
    return rate * balance, True, "The tax estimate uses the stated annual rate and average balance because reported interest includes home-country hedging."


def _booking(position, home):
    booking = text(position.get("booking_entity"))
    if not booking:
        return home
    if code(position.get("booking_country")):
        return code(position["booking_country"])
    # The workbook asks for a country code at the end of the booking-entity cell.
    match = re.search(r"(?:^|[\s,(;/\[])([A-Z]{2})[\s\].)]*$", booking)
    return match.group(1) if match else ""


def cross_border_scope_gaps(position, home):
    """Fields that could change whether this position belongs in the national tax table."""
    counterparty = code(position.get("country"))
    booking = _booking(position, home)
    if counterparty == home or (booking and booking != home):
        return []
    missing = []
    if not counterparty:
        missing.append("country")
    if not booking:
        missing.append("booking_entity")
    return missing


def build_country(companies, committees, fx_rates=None, country_currency=None):
    """Combine one country's records. FX keys are (source, target, year);
    values are local currency units for one unit of the reporting currency.
    Use audited year-end ECB rates for each requested currency pair and year.
    """
    if not companies:
        raise ValueError("A country page needs at least one assessed company")
    home = code(companies[0]["country"])
    if not home or any(code(c["country"]) != home for c in companies):
        raise ValueError("Each country page needs one shared home-country code")
    if any(company.get("year", 2025) != 2025 for company in companies):
        raise ValueError("The country template requires the 2025 assessment year")
    names = [c["name"] for c in companies]
    if len(set(map(words, names))) != len(names):
        raise ValueError(f"{home}: duplicate company name, check the workbook list")
    currency = country_currency or HOME_CURRENCY.get(home)
    if not currency:
        currencies = {c["currency"] for c in companies}
        if len(currencies) != 1:
            raise ValueError(f"Specify the currency for the {home} country page")
        currency = currencies.pop()
    def fx(company, year):
        src = company["currency"]
        if src == currency:
            return 1.0
        rate = (fx_rates or {}).get((src, currency, year))
        if number(rate) is None or rate <= 0:
            raise ValueError(f"{company['name']}: supply the year-end {year} ECB conversion rate in {currency} per {src}")
        return rate

    all_positions = []
    effects = {d: {"home": [], "abroad": [], "interest": [], "countries": set(), "firms": set()}
               for d in ("loan", "deposit")}
    comparable = {kind: {"home": [], "abroad": []} for kind in effects}
    zero_contributions = {direction: {side: [] for side in ("home", "abroad", "interest")} for direction in effects}
    size_zeros = []
    sizes = {direction: {year: {"balance": [], "ebitda": []} for year in (2024, 2025)} for direction in effects}

    exclusions = Counter()
    coverage = {d: {} for d in effects}
    amounts = {key: [] for key in ("above", "below", "equal", "unknown")}
    movements, tax_paid, ratios, hedge_notes, share_excluded = [], [], {}, [], []
    # D-163: Track domestic loans for the note
    domestic_loans = {"firms": set(), "owed": [], "tax_saving": []}
    unstated_loans = {"firms": set(), "home": []}
    for c in companies:
        factor = fx(c, 2025)
        prior_factor = fx(c, 2024)
        tax = number(c.get("tax_paid"))
        tax_paid.append(None if tax is None else tax * factor)
        ids, pairs = set(), set()
        company_effects = {direction: {side: [] for side in ("home", "abroad", "interest")} for direction in effects}
        company_bands = {band: [] for band in amounts}
        unstated_home = []
        # An empty register does not establish that the firm had no group loans
        # or deposits. Keep both scopes unknown without inventing a position.
        if not c["positions"]:
            for direction, sides in company_effects.items():
                for side, contributions in sides.items():
                    contributions.append(None)
                    zero_contributions[direction][side].append(dict(company=c["name"], fields=["register"]))

        for p in c["positions"]:
            direction = p["direction"]
            cp = code(p.get("country"))
            pair = (words(p.get("name")), cp, direction)
            if p["id"] in ids or (p.get("named") and pair in pairs):
                raise ValueError(f"{c['name']}: duplicate position ID or counterparty and direction at {p['id']}")
            ids.add(p["id"])
            pairs.add(pair)
            end = number(p["balance"].get(2025))
            if end == 0:
                # Section 4 counts positions outstanding at year end. Retain
                # the original company history for D4 and the change in debt.
                continue
            fields = _disclosures(c, p)
            for field, disclosure in fields.items():
                coverage[direction].setdefault(field, Counter())[disclosure] += 1
            all_positions.append((c, p, fields))
            if direction == "loan":
                # D-152: Only include tested loans (C1 positions) in break-even stake test shares
                if p.get("is_c1"):
                    band = p.get("outcome")
                    if band not in amounts:
                        band = "unknown"
                    company_bands[band].append(None if end is None else end * factor)
                # Non-C1 loans are not tested and don't contribute to the shares
            scope_gaps = cross_border_scope_gaps(p, home)
            # D-157: a loan booked at home with no stated lender country has
            # its own block. It cannot change the confirmed foreign total.
            if direction == "loan" and scope_gaps == ["country"]:
                unstated_loans["firms"].add(c["name"])
                unstated_home.append(scaled(p.get("home_tax_reduction"), -factor))
                zero_contributions["loan"]["interest"].append(
                    dict(company=c["name"], position=p["id"], fields=scope_gaps))
                exclusions["counterparty country missing"] += 1
                continue
            if scope_gaps:
                record = dict(company=c["name"], position=p["id"], fields=scope_gaps)
                for side in zero_contributions[direction]:
                    zero_contributions[direction][side].append(record)
                    company_effects[direction][side].append(None)
            if cp == home:
                # D-163, D-182: the note on domestic group loans counts loans only (not deposits): the amount owed
                # at the end of 2025 and the tax saving on their interest, both in the country's currency.
                if direction == "loan":
                    domestic_loans["firms"].add(c["name"])
                    domestic_loans["owed"].append(None if end is None else end * factor)
                    home_tax = p.get("home_tax_reduction")
                    if home_tax is None:
                        interest, adjusted, adjustment_note = _tax_interest(c, p)
                        home_tax = None if interest is None else _interest_tax(c.get("tax_rate"), interest)
                    domestic_loans["tax_saving"].append(scaled(home_tax, factor))
                exclusions["domestic counterparty"] += 1
                continue
            booking = _booking(p, home)
            if booking and booking != home:
                exclusions["booked outside the home country"] += 1
                continue
            if not cp or not booking:
                exclusions["counterparty country missing" if not cp else "booking country unclear"] += 1
                continue
            e = company_effects[direction]
            # The tax base covers all companies with positions abroad, even
            # when a second loan is outside the lender test.
            if end is not None and end != 0:
                effects[direction]["countries"].add(cp)
                effects[direction]["firms"].add(c["name"])
            interest, adjusted, adjustment_note = _tax_interest(c, p)
            if adjustment_note:
                hedge_notes.append(f"{c['name']}, {_publication_id(c, p)}: {adjustment_note}")
            e["interest"].append(None if interest is None else interest * factor)
            if interest is None:
                zero_contributions[direction]["interest"].append(dict(company=c["name"], position=p["id"], fields=["interest"]))
            if direction == "loan":
                # Sections 4 and 8.2: home relief covers every qualifying loan.
                # Only C1 contributes to the separately defined foreign tax.
                home_rate, foreign_rate = c.get("tax_rate"), p.get("lender_tax")
                home_tax = _interest_tax(home_rate, interest)
                if not adjusted and "home_tax_reduction" in p:
                    recorded = p["home_tax_reduction"]
                    if recorded is not None or home_tax != (0, 0):
                        home_tax = recorded
                e["home"].append(scaled(home_tax, -factor))
                home_field, foreign_field = "deduction", "funding"
                if p.get("is_c1"):
                    foreign_tax = _interest_tax(foreign_rate, interest)
                    e["abroad"].append(scaled(foreign_tax, factor))
            else:
                home_rate, foreign_rate = c["shared"].get("tau_B"), p.get("country_rate")
                e["home"].append(scaled(_interest_tax(home_rate, interest), factor))
                e["abroad"].append(scaled(_interest_tax(foreign_rate, interest), -factor))
                home_field, foreign_field = "tau_B", "country_rate"
            for side, rate, field in (("home", home_rate, home_field), ("abroad", foreign_rate, foreign_field)):
                if side == "abroad" and direction == "loan" and not p.get("is_c1"):
                    continue
                if e[side][-1] is None:
                    fields = (["interest"] if interest is None else []) + ([field] if interval(rate) is None else [])
                    zero_contributions[direction][side].append(dict(company=c["name"], position=p["id"], fields=fields or [field]))

        # Calculate a complete company contribution first, separately for interest,
        # home tax and foreign tax. A domestic-only company has no eligible
        # contribution and cannot turn another company's unknown value into zero.
        if unstated_home:
            value = None if None in unstated_home else add_ranges(unstated_home)
            unstated_loans["home"].append(value)
        for direction, sides in company_effects.items():
            # Keep paired country totals aligned when C1 is domestic but a
            # different loan is foreign. No foreign C1 tax is then established.
            if direction == "loan" and sides["home"] and not sides["abroad"]:
                sides["abroad"].append(None)
            for side, positions in sides.items():
                if not positions:
                    continue
                value = None
                if all(v is not None for v in positions):
                    value = total(positions) if side=="interest" else add_ranges(positions)
                effects[direction][side].append(value)
                if side!="interest" and tax is not None:
                    comparable[direction][side].append(value)

        # The country uses the same annual S/C and EBITDA as the company
        # publication. A partial set of positions or an isolated EBIT value
        # cannot establish the company's year-end balance or EBITDA.
        for direction, symbol in (("loan","S"), ("deposit","C")):
            positions = [p for p in c["positions"] if p["direction"]==direction]
            if not positions:
                continue
            for year, conversion in ((2024,prior_factor),(2025,factor)):
                size = sizes[direction][year]
                annual = c["annual"].get(year,{})
                balance = number(annual.get(symbol))
                ebitda = number(annual.get("EBITDA"))
                size["balance"].append(None if balance is None else balance * conversion)
                size["ebitda"].append(None if ebitda is None else ebitda * conversion)
                if balance is None:
                    missing = [p for p in positions if number(p["balance"].get(year)) is None]
                    size_zeros.extend(dict(company=c["name"], position=p["id"], direction=direction, field="pos_end", year=year)
                                      for p in missing)
                    if not missing:
                        size_zeros.append(dict(company=c["name"],direction=direction,field=symbol,year=year))
                if ebitda is None:
                    size_zeros.append(dict(company=c["name"], direction=direction, field="ebitda", year=year))
            if direction=="loan":
                current = number(c["annual"].get(2025,{}).get("S"))
                prior = number(c["annual"].get(2024,{}).get("S"))
                change = None if current is None or prior is None else current * factor - prior * prior_factor
                movements.append((c,change))
                # All bands use the same set of companies with allocable balances.
                if current is None or any(v is None for group in company_bands.values() for v in group):
                    share_excluded.append(c["name"])
                else:
                    for band, balances in company_bands.items():
                        amounts[band].extend(balances)

    for direction, years in sizes.items():
        for year, size in years.items():
            size["balance"] = total(size["balance"])
            size["ebitda"] = total(size["ebitda"])
            ratios[direction, year] = ratio(size["balance"], size["ebitda"])
    borrower_ebitda = sizes["loan"][2025]["ebitda"]
    amounts = {key: total(v) for key, v in amounts.items()}
    loan_balance = total(amounts.values())
    shares = {key: ratio(v, loan_balance) for key, v in amounts.items()}
    # D-152: Calculate tested share (C1 loans / all loans)
    all_loan_balance = _complete_sum(
        number(p["balance"].get(2025)) * fx(c, 2025) if number(p["balance"].get(2025)) is not None else None
        for c, p, _ in all_positions if p["direction"] == "loan")
    tested_share = ratio(loan_balance, all_loan_balance)
    for e in effects.values():
        e["interest"] = total(e["interest"])
        e["countries"], e["firms"] = sorted(e["countries"]), sorted(e["firms"])
    unstated_loans["firms"] = sorted(unstated_loans["firms"])
    unstated_loans["home"] = add_ranges(unstated_loans["home"])
    # D-170: each block counts its own borrowers or depositors once, in
    # country currency. One missing tax amount makes that base incomplete.
    for block in [*effects.values(), unstated_loans]:
        block["tax_base"] = _complete_sum(t for c, t in zip(companies, tax_paid) if c["name"] in block["firms"])
    for e in [*effects.values(), *comparable.values()]:
        # Each pair belongs to one company. Never construct a net from the
        # home tax of one company and the foreign tax of a different company.
        pairs = list(zip(e["home"], e["abroad"]))
        net_home = add_ranges(a if a is not None and b is not None else None for a,b in pairs)
        net_abroad = add_ranges(b if a is not None and b is not None else None for a,b in pairs)
        e["net_components"] = {"home": net_home, "abroad": net_abroad}
        e["net"] = add_ranges([net_home, net_abroad])
        e["home"], e["abroad"] = add_ranges(e["home"]), add_ranges(e["abroad"])
    for gaps in zero_contributions.values():
        gaps["net"] = [dict(record, side=side) for side in ("home", "abroad") for record in gaps[side]]
    loan_change = total(change for c, change in movements)
    out = {"country": home, "name": COUNTRIES.get(home, home), "currency": currency, "year": 2025,
           "companies": companies, "tax_paid": total(tax_paid),
           "tax_excluded": [c["name"] for c,t in zip(companies, tax_paid) if t is None],
           "effects": effects, "comparable_effects": comparable, "zero_contributions": zero_contributions,
           "sizes": sizes, "size_zero_contributions": size_zeros, "shares": shares, "share_excluded": share_excluded,
           "tested_share": tested_share, "amounts": amounts, "all_loan_balance": all_loan_balance,
           "ratios": ratios, "movements": movements, "loan_increase": loan_change,
           "loan_increase_to_ebitda": ratio(loan_change, borrower_ebitda),
           "coverage": coverage, "all_positions": all_positions, "exclusions": exclusions, "interest_notes": hedge_notes,
           "domestic_loans": domestic_loans, "unstated_loans": unstated_loans,
           # Deposits with group counterparties abroad, year-end 2025, in the country's currency
           # (not known if any balance is missing: no partial total shown as complete)
           "deposit_abroad_balance": _complete_sum(number(p["balance"].get(2025)) * fx(c, 2025)
                                                   if number(p["balance"].get(2025)) is not None else None
                                                   for c, p, _ in all_positions
                                                   if p["direction"] == "deposit" and code(p.get("country")) != home)}
    out["document"] = country_document(out, committees)
    return out


# 3. Format the same country estimates for the country page and the overview.
# Formatting converts thousands to millions only for display. In the country
# tax table the displayed net adds the two displayed components, as in Spain.
def fmt(value, digits=1):
    if number(value) is None:
        return "not known"
    rounded = Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    if rounded == 0:
        rounded = abs(rounded)
    return f"{rounded:,.{digits}f}"


def span(value, factor=1, digits=1, suffix="", signed=False):
    bounds = scaled(value, factor)
    if bounds is None:
        return "not known"
    rendered = []
    for endpoint in bounds:
        result = fmt(endpoint, digits)
        if signed and endpoint > 0 and not result.startswith("0." + "0"*digits) and result != "0":
            result = "+" + result
        rendered.append(result + suffix)
    return rendered[0] if rendered[0] == rendered[1] else " to ".join(rendered)


def table(caption, headers, rows):
    return {"caption": caption, "headers": headers, "rows": rows}


def section(heading, paragraphs=(), tables=()):
    return {"heading": heading, "paragraphs": list(paragraphs), "tables": list(tables)}


FIELD_NAMES = {"amount": "Amount at each year-end, 2022–25",
               "interest": "Interest for the year", "deduction": "Current tax and interest-limit test",
               "name": "Group counterparty named", "country": "Country of group counterparty",
               "funding": "Group counterparty’s funding and tax", "rate": "Interest rate, or how it is set",
               "maturity": "Maturity or withdrawal notice", "early": "Early repayment or sale of the company",
               "stake": "Parent’s ownership stake", "purpose": "Stated purpose of increases in loans"}


def disclosure_text(counts):
    if not counts:
        return "0 of 0"
    result = f"{counts['stated']} of {sum(counts.values())}"
    notes = []
    for key in ("partly", "estimated", "missing"):
        if counts[key]:
            notes.append(f"{counts[key]} {'not entered' if key == 'missing' else key}")
    return result + (" (" + ", ".join(notes) + ")" if notes else "")


def _net_for_print(effects):
    # Example target: +14.2 less 28.1 gives −13.9 million. Calculations and
    # percentage shares retain the exact amounts in effects["net"].
    components = effects.get("net_components", effects)
    vals = [scaled(components[k], .001) for k in ("home", "abroad")]
    if any(v is None for v in vals):
        return None
    return tuple(sum(float(fmt(v[i], 1).replace(",", "")) for v in vals) * 1000 for i in (0, 1))


def tax_percent(value, base):
    return span(value, 100 / base, suffix="%", signed=True) if number(base) is not None and base > 0 else "n.a."


def _publication_id(company, position):
    same = [p for p in company["positions"] if p["direction"] == position["direction"]]
    same.sort(key=lambda p: (number(p["balance"].get(2025)) is None, -(p["balance"].get(2025) or 0), p["id"]))
    prefix = "L" if position["direction"] == "loan" else "D"
    return prefix + str(next(i for i, p in enumerate(same, 1) if p["id"] == position["id"]))


def access_firm_match(name, candidates):
    """Some logs append a parent in parentheses to the assessed company's name."""
    match = firm_match(name, candidates)
    if match is not None:
        return match
    aliases = [key for key in candidates if "(" in key and
               firm_match(name, {re.sub(r"\s*\([^()]*\)\s*$", "", key)})]
    return aliases[0] if len(aliases) == 1 else None


def _access_route(value):
    """Use only the access categories. A URL may contain a private path or query."""
    category = text(value).casefold().split(":", 1)[0].strip()
    if category in ("website", "company website", "register", "registry", "registration"):
        return category
    if category in ("http", "https") or category.startswith("www."):
        return "website"
    return "not known" if category else "route not entered"


def _publication_fields(company, attempts):
    # Column G is a private working note. Reconstruct the two report fields
    # only from labelled entries that match known issuers and access categories.
    # Never copy unmatched prose, personal contacts or arbitrary URLs.
    issuers = [company.get("parent"), company["name"]]
    issuers.extend(s.get("issuer") for s in company.get("sources", []) if s.get("type") == "GRP")
    notes = [a["publisher_venue"] for a in attempts if a.get("publisher_venue")]
    if not notes:
        return "Unrecorded"
    publishers, places = set(), set()
    for note in notes:
        for field in re.split(r"[;|\n]", note):
            parts = re.split(r"[:=]", field, maxsplit=1)
            if len(parts) != 2 or not parts[1].strip():
                continue
            key, value = parts
            if key.strip().casefold() == "publisher":
                publishers.update(s for s in issuers if s and words(s) == words(value))
            elif key.strip().casefold() in ("where", "venue", "location"):
                places.add(_access_route(value))
    return ("publisher: " + (", ".join(sorted(publishers)) or "not known") +
            "; where: " + (", ".join(sorted(places)) or "not known"))


def _access_rows(country, committees):
    rows = []
    for company in country["companies"]:
        firm = company["name"]
        committee_names = set(r["firm"] for r in committees["access"] if r["firm"])
        match = access_firm_match(firm, committee_names)
        attempts = [r for r in committees["access"] if r["firm"] == match]
        summary = Counter()
        for attempt in attempts:
            result = text(attempt["result"]).casefold()
            if result not in ("worked", "blocked", "not found", "not yet due", "not available", "not published"):
                result = "not known" if result else "result not entered"
            summary[_access_route(attempt["route"]), result] += 1
        results = ", ".join(f"{route}: {result} ({count})" for (route, result), count in sorted(summary.items()))
        rule = committees["publication"].get(code(company.get("parent_country"))) or "Unrecorded"
        # Column G records the publisher and where the report was actually found.
        # Keep it separate from the legal requirement and from unsuccessful attempts.
        rows.append([company.get("parent") or "not entered", firm, rule, _publication_fields(company, attempts),
                     results or "No attempt recorded"])
    return rows


def lender_funding(company, position):
    """Describe C1's inferred funding mix only when its own accounts are in use."""
    basis = text(position.get("lender_tax_basis"))
    if not position.get("has_funding_inputs") and basis != "C1 own accounts":
        return basis or "funding not entered"
    own = number(company["parameters"].get("theta"))
    if own is None or not 0 <= own <= 1:
        return "Funding mix unavailable in the lender's accounts"
    traced = position.get("funding_from_lender_accounts", basis == "C1 own accounts")
    source = "lender's accounts" if traced else "reported funding inputs"
    if own == 1:
        return f"Funded with own capital ({source})"
    if own == 0:
        return f"Funded with borrowed money ({source})"
    return f"{span(own, 100, 0, '%')} own capital and {span(1-own, 100, 0, '%')} borrowed money ({source})"


def _size_sentence(d, direction, year, firms):
    """Describe an annual size ratio and count each disclosed company input separately."""
    symbol, group = ("S", "borrowing") if direction=="loan" else ("C", "depositing")
    balance_count = sum(number(c["annual"].get(year, {}).get(symbol)) is not None for c in firms)
    ebitda_count = sum(number(c["annual"].get(year, {}).get("EBITDA")) is not None for c in firms)
    value = d["ratios"][direction, year]
    label = "group-loan-to-EBITDA ratio" if direction=="loan" else "deposit-to-EBITDA ratio"
    sentence = f"The {year} {label} was {span(value)}." if value is not None else f"The {year} {label} is not known."
    n = len(firms)
    if balance_count < n or ebitda_count < n:
        noun = "company" if n==1 else "companies"
        sentence += (f" Of the {n} {group} {noun}, {balance_count} supplied a complete year-end {direction} balance "
                     f"and {ebitda_count} supplied EBITDA.")
    return sentence


def country_document(d, committees):
    name, home, currency = d["name"], d["country"], d["currency"]
    firms = [c["name"] for c in d["companies"]]
    tax_rows, notes = [], []
    # D-163: Track domestic loan information for the note
    domestic_loan_count = len(d.get("domestic_loans", {}).get("firms", set()))
    
    for direction, labels in (("loan", ("Loans from counterparties abroad", "Tax reduced at home", "Tax collected abroad")),
                              ("deposit", ("Deposits with counterparties abroad", "Tax collected at home", "Tax reduced abroad"))):
        e = d["effects"][direction]
        title, at_home, abroad = labels
        # D-171: Check if all tax effects for this direction are not known
        all_effects_unknown = (e["home"] is None or all(v is None for v in (e["home"] if isinstance(e["home"], (list, tuple)) else [e["home"]]))) and \
                             (e["abroad"] is None or all(v is None for v in (e["abroad"] if isinstance(e["abroad"], (list, tuple)) else [e["abroad"]]))) and \
                             (_net_for_print(e) is None)
        if all_effects_unknown and direction == "deposit":
            # For deposits with all unknown effects, use simplified note
            # Use the deposit balance from all_positions
            # The balances in all_positions are already in the country currency (FX applied in build_country)
            # Deposits abroad only (not with group companies at home), in the country's currency
            total_balance = d.get("deposit_abroad_balance")
            if total_balance and total_balance != 0:
                balance_million = span(total_balance, .001)
            else:
                balance_million = "not known"
            company_count = len(e['firms'])
            company_text = "one company" if company_count == 1 else f"{company_count} companies"
            amount_text = f"{currency} {balance_million} million" if balance_million != "not known" else "amount not known"
            note_text = f"the deposit abroad: {company_text}, {amount_text}; the interest is not reported."
            notes.append(note_text)
        elif e["firms"]:
            # One line per block with positions; country names, the amount in the country's currency (D-160 gap words)
            article = {"Netherlands": "the Netherlands", "United States": "the United States"}
            countries_text = ", ".join(article.get(COUNTRIES.get(x, x), COUNTRIES.get(x, x)) for x in e["countries"]) or "not stated"
            interest = span(e["interest"], .001)
            interest_text = f"{currency} {interest} million" if interest != "not known" else "not known"
            notes.append(f"{title}: {len(e['firms'])} {'company' if len(e['firms']) == 1 else 'companies'}; "
                         f"counterparty countries: {countries_text}. Interest for 2025: {interest_text}.")
        comparable = d["comparable_effects"][direction]
        for label, printed, numerator in ((at_home, e["home"], comparable["home"]), (abroad, e["abroad"], comparable["abroad"]),
                                          ("Net across all countries", _net_for_print(e), _net_for_print(comparable))):
            tax_rows.append([title.split(" ")[0] + " · " + label, span(printed, .001, signed=True), tax_percent(numerator, d["tax_paid"])])
    
    # D-163, D-171: Add note for domestic loans
    if domestic_loan_count > 0:
        owed = d["domestic_loans"]["owed"]
        owed_text = span(sum(owed), .001) if owed and all(x is not None for x in owed) else "not known"
        savings = d["domestic_loans"]["tax_saving"]
        saving = ((sum(x[0] for x in savings), sum(x[1] for x in savings))
                  if savings and all(x is not None for x in savings) else None)
        saving_text = f" {currency} {span(saving, .001)} million" if saving is not None else ": not known"
        owed_text = f"{currency} {owed_text} million" if owed_text != "not known" else "amount owed not known"
        companies_text = "1 company" if domestic_loan_count == 1 else f"{domestic_loan_count} companies"
        notes.append(f"Loans from group counterparties in {name}: {companies_text}, {owed_text}"
                     f"{' owed' if not owed_text.startswith('amount') else ''}; the interest is taxed in {name} "
                     f"(tax saving{saving_text}; within a tax group, no tax is saved).")

    matched_count = len(firms) - len(d["tax_excluded"])
    if d["tax_paid"] is None:
        notes.append("Domestic current income tax is unavailable for all assessed companies, so the percentage cannot be calculated.")
    else:
        scope = "the assessed company" if len(firms)==1 else f"{matched_count} of the {len(firms)} companies"
        denominator = f"The percentage denominator is {span(d['tax_paid'], .001)} million {currency} of domestic current income tax for {scope}, including subsidiaries taxed with them."
        if d["tax_paid"] <= 0:
            denominator += " The reported total must be positive to calculate a percentage."
        notes.append(denominator)
    if d["tax_excluded"]:
        notes.append("Domestic current tax is unavailable for " + ", ".join(d["tax_excluded"]) +
                     ". Their positions remain in the amounts column. The percentage column excludes these companies from both the tax effects and the tax-paid base.")
    if d["exclusions"]:
        notes.append("Positions excluded from the tax table: " + ", ".join(f"{n} {reason}" for reason, n in sorted(d["exclusions"].items())) + ".")
    missing_effect = any(gaps for by_side in d["zero_contributions"].values() for gaps in by_side.values())
    net_rule = ("The displayed net adds the two rounded amounts for companies with both tax effects available."
                if missing_effect else "The displayed net adds the two rounded amounts.")
    notes.append(net_rule + " Net percentages use this displayed net. Other percentages use unrounded amounts. The estimates exclude withholding tax.")
    if missing_effect:
        notes.append("The country total adds companies with a complete figure for the relevant tax effect. If every potentially eligible company lacks it, the amount is unavailable.")
    notes.extend(d["interest_notes"])
    # D-171: Add note for country-not-stated block
    unknown_loans = [(c,p) for c,p,_ in d["all_positions"] if p["direction"] == "loan" and not code(p.get("country"))
                     and _booking(p, home) == home]
    if unknown_loans:
        # The note should end with "so the tax on the interest at the lender is not known"
        notes.append("Loans from group counterparties, country not stated, so the tax on the interest at the lender is not known.")
    shares = d["shares"]
    tested_share = d.get("tested_share")
    if shares["above"] is not None:
        # D-152: Report tested share and shares over tested loans only
        if tested_share is not None:
            # D-174: Only report for loans where tax the lender pays is published
            # Calculate shares relative to known results only
            amounts = d.get("amounts", {})
            known_balance = (amounts.get("above", 0) or 0) + (amounts.get("below", 0) or 0) + (amounts.get("equal", 0) or 0)
            if known_balance > 0:
                known_shares = {k: ratio(v, known_balance) for k, v in amounts.items() if k != "unknown"}
            else:
                known_shares = {}
            
            # D-158/D-174: wording update - only report known results
            if known_balance > 0:
                # D-174: Use the ratio of known results to all loans
                all_loan_balance = d.get("all_loan_balance")
                known_share = ratio(known_balance, all_loan_balance) if all_loan_balance and all_loan_balance > 0 else None
                sentence = (f"The break-even stake test covers each company's largest group loan from abroad (or its largest group loan where none is from abroad) where the tax the lender pays on the interest is published, together {span(known_share, 100, 1, '%')} of the group loans by amount owed. "
                            f"We estimate that for {span(known_shares.get('above', 0), 100, 0, '%')} of these loans, the group held more than the break-even stake, so they lowered the group's tax; "
                            f"for {span(known_shares.get('below', 0), 100, 0, '%')} it held less, so they raised it.")
                # Save sentence for take-aways
                d["takeaway_sentence"] = sentence
            else:
                # No known results
                sentence = "The break-even stake test covers each company's largest group loan from abroad (or its largest group loan where none is from abroad) where the tax the lender pays on the interest is published, but no results are known."
                d["takeaway_sentence"] = sentence
        else:
            # D-174: No tested share, but still use the new wording
            sentence = (f"By amount owed on all group loans at year-end, the group held more than the break-even stake for {span(shares['above'], 100, 0, '%')}, "
                        f"less for {span(shares['below'], 100, 0, '%')}, and the result was undetermined for {span(shares.get('equal', 0), 100, 0, '%')}. ")
        if shares.get("equal"):
            sentence += f" The stakes were equal for {span(shares['equal'], 100, 0, '%')}."
        notes.append(sentence)
    for c, p, f in d["all_positions"]:
        if _booking(p, home) == home and code(p.get("country")) not in (home, ""):
            label = f"{c['name']}, {_publication_id(c,p)} ({p['country']})"
            if p["direction"] == "loan":
                basis = lender_funding(c, p)
                notes.append(f"{label}: lender tax per 100 of interest, {span(p.get('lender_tax'), 100)}. "
                             f"Interest: {p.get('interest_basis') or 'not entered'}." + (f" Funding: {basis}." if basis else ""))
            else:
                notes.append(f"{label}: the counterparty is assumed to deduct deposit interest at the statutory rate of {span(p.get('country_rate'), 100, 1, '%')}.")
    sec_tax = section("1  Corporate income tax", notes,
                      [table("Tax on positions with identified counterparties abroad", ["Tax effect", f"{currency} million", TAX_PERCENT_LABEL], tax_rows)])
    ratios = d["ratios"]
    size_notes = []
    if d["movements"]:
        if any(r["direction"]=="loan" for r in d["size_zero_contributions"]):
            borrowers = [c for c,_ in d["movements"]]
            size_notes.extend(_size_sentence(d,"loan",year,borrowers) for year in (2025,2024))
            n = len(borrowers)
            complete = sum(change is not None for _,change in d["movements"])
            if complete:
                text_change = f"Group loans changed by {currency} {span(d['loan_increase'], .001, signed=True)} million in 2025"
                r = d["loan_increase_to_ebitda"]
                if r is not None:
                    text_change += (", less than 0.1 times" if abs(r) < 0.05 else f", {span(abs(r))} times") + " the borrowers’ 2025 EBITDA"
                size_notes.append(text_change + f"; the change counts the {complete} of {n} borrowing companies with amounts for both years.")
            else:
                size_notes.append("The change in group loans is not known: no borrowing company has amounts for both years.")
        else:
            # D-187: amounts as "[currency] x million"; a ratio rounding to 0.0 reads "less than 0.1 times"
            r = d['loan_increase_to_ebitda']
            r_text = ("less than 0.1 times" if number(r) is not None and abs(r) < 0.05 else f"{span(abs(r) if number(r) is not None else r)} times")
            changes = [(c, ch) for c, ch in d["movements"] if number(ch) is not None and ch != 0]
            by_company = "; ".join(f"{c['name']} {currency} {span(ch, .001, signed=True)} million" for c, ch in changes)
            size_notes.append(f"Group loans owed by the borrowing companies equalled {span(ratios['loan', 2025])} times their combined EBITDA in 2025 and {span(ratios['loan', 2024])} times in 2024. "
                              f"Group loans changed by {currency} {span(d['loan_increase'], .001, signed=True)} million in 2025, {r_text} the borrowers’ 2025 EBITDA"
                              + (f": {by_company}." if by_company else "."))
        for c, change in d["movements"]:
            if number(change) is None or change == 0:
                continue
            rec = c.get("purposes", {}).get(2025, {})
            info = text(rec.get("note")) if isinstance(rec, dict) else ""
            quote = text(rec.get("quote")) if isinstance(rec, dict) else ""
            reported_purpose = text(rec.get("value")) if isinstance(rec, dict) else text(rec)
            sentence = ""
            if reported_purpose and reported_purpose not in ("none stated", "NOT_FOUND"):
                sentence = f"{c['name']}: stated purpose: {reported_purpose}." + (f" The company reports “{quote}”." if quote else "")
            elif info:
                sentence = f"{c['name']}: " + info[:1].lower() + info[1:].rstrip(".") + "."
            if sentence:
                size_notes.append(sentence)
    else:
        size_notes.append("None of the companies assessed reported group loans.")
    depositors = [c for c in d["companies"] if any(p["direction"] == "deposit" for p in c["positions"])]
    if depositors:
        whose = depositors[0]["name"] if len(depositors) == 1 else f"the {len(depositors)} depositing companies"
        denominator = "its EBITDA" if len(depositors) == 1 else "their combined EBITDA"
        if any(r["direction"]=="deposit" and r["year"]==2025 for r in d["size_zero_contributions"]):
            size_notes.append(_size_sentence(d,"deposit",2025,depositors))
        elif ratios["deposit", 2025] is None:
            size_notes.append(f"The 2025 deposit-to-EBITDA ratio is unavailable for {whose}.")
        else:
            size_notes.append(f"Deposits of {whose} equalled {span(ratios['deposit', 2025])} times {denominator} in 2025.")
        for c in depositors:
            a = c["annual"][2025]
            if any(p["direction"] == "loan" for p in c["positions"]):
                size_notes.append(f"{c['name']} also owed group loans equal to {span(ratio(a.get('S'), a.get('EBITDA')))} times its EBITDA.")
    else:
        size_notes.append("None of the companies assessed reported deposits with the group.")
    sec_tax["tables_first"] = True
    sec_size = section("2  Size of group loans and deposits", size_notes)
    sources, disclosure_counts = [], []
    for direction, label in (("loan", "Group loans"), ("deposit", "Deposits with group counterparties")):
        fields = d["coverage"][direction]
        keys = ["amount", "interest", "deduction", "name", "country", "funding", "rate", "maturity", "early", "stake", "purpose"] if direction == "loan" else ["amount", "interest", "name", "country", "rate", "maturity", "early"]
        population = [(c, p, f) for c, p, f in d["all_positions"] if p["direction"] == direction]
        rows = []
        for field in keys:
            exceptions = [f"{c['name']}, {_publication_id(c,p)}: {f[field]}" for c,p,f in population if field in f and f[field] != "stated"]
            rows.append([FIELD_NAMES[field], disclosure_text(fields.get(field)), "; ".join(exceptions) or "—"])
        count = len({c["name"] for c,p,f in population})
        position_noun = direction if len(population)==1 else direction+"s"
        company_noun = "company" if count==1 else "companies"
        disclosure_counts.append(f"{len(population)} {position_noun} across {count} {company_noun}")
        sources.append(table(label, ["Input", "Stated in reports", "Other positions"], rows))
    sources.append(table("Public country-by-country reports", ["Group", "Company assessed", "Required venue", "Publisher and location reported", "Access attempts"],
                         _access_rows(d, committees)))
    sec_source = section("3  Sources and transparency",
                         ["The disclosure tables cover " + " and ".join(disclosure_counts) + ".",
                          "One position is counted for each company, group counterparty and direction. A joint interest total counts as partly stated for each linked position. The purpose count covers loans whose balances rose from 2024 to 2025.",
                          "A group loan is an amount owed to a group counterparty. A deposit is an amount placed with one. EBITDA means earnings before interest, taxes, depreciation and amortisation. The break-even group stake is the smallest ownership share at which a group loan lowers the group’s tax."],
                         sources)
    sec_source["new_page"] = True
    if len(firms)==1:
        intro = f"This page covers one listed non-financial company, {firms[0]}, controlled by a multinational group. Its company document gives the terms and individual sources."
    else:
        intro = (f"This page covers {len(firms)} listed non-financial companies controlled by multinational groups: "
                 + ", ".join(firms).rstrip(".") + ". Their company documents give the terms and individual sources.")
    return {"title": f"{name}, 2025: tax consequences of intra-group loans and deposits",
            "intro": intro,
            "sections": [sec_tax, sec_size, sec_source]}


def _overview_rate(official, copies, field, description, committee):
    """Use a numeric committee entry first, then agreeing nonblank copies for this same rate."""
    if number(official) is not None:
        return official, None
    entered = [(company, value) for company, value in copies if number(value) is not None]
    if entered and all(math.isclose(value, entered[0][1], rel_tol=0, abs_tol=1e-12) for _, value in entered):
        return entered[0][1], None
    conflict = bool(entered)
    reason = (f"The company copies of {description} disagree. No committee entry resolves the difference."
              if conflict else f"No value for {description} is entered in the committee form or the relevant company copies.")
    causes = []
    for company, value in (entered if conflict else copies):
        cause = dict(company=company["name"], sheet="Shared inputs", field=field, year=2025)
        if conflict:
            cause.update(category="conflict", submitted_value=value,
                         detail=f"This workbook records {value:.6%}. Other company copies record a different rate.")
        causes.append(cause)
    if not conflict:
        causes.append(committee)
    return None, dict(reason=reason, causes=causes)


def build_overview(countries, committees):
    """Compare percentages and disclosure counts. Never add amounts across currencies."""
    if not countries:
        raise ValueError("An overview requires at least one country page")
    if len({c["country"] for c in countries}) != len(countries):
        raise ValueError("The overview received two pages for the same country")
    fields = ("name", "country", "interest", "rate", "maturity", "early", "funding")
    columns = [(d, direction) for d in countries for direction in ("loan", "deposit")]
    counts = []
    for field in ("companies", "positions") + fields:
        row = []
        for d, direction in columns:
            positions = [(c,p) for c,p,_ in d["all_positions"] if p["direction"] == direction]
            if field == "companies":
                value = str(len({c["name"] for c,p in positions}))
            elif field == "positions":
                value = str(len(positions))
            elif field == "funding" and direction == "deposit":
                value = "—"
            else:
                value = disclosure_text(d["coverage"][direction].get(field))
            row.append(value)
        label = {"companies": "Companies", "positions": "Positions assessed"}.get(field, FIELD_NAMES.get(field))
        counts.append([label] + row)
    transparency = table("What the published reports disclose",
                         ["Input"] + [f"{d['name']} · {k}s" for d,k in columns], counts)
    # Add takeaway sentence if available
    paragraphs = ["Several loans to the same group counterparty count once per borrowing company. Joint interest counts as partly stated for each linked position."]
    if "takeaway_sentence" in d:
        paragraphs.append(d["takeaway_sentence"])
    sec1 = section("1  Transparency of intra-group loans and deposits",
                   paragraphs,
                   [transparency])

    country_names = [d["name"] for d in countries]
    rule_rows = []
    companies = [company for country in countries for company in country["companies"]]
    rate_gaps = {"reference": {}, "statutory": {}}
    for d in countries:
        currency = d["currency"]
        # The benchmark belongs to the currency. A company reporting in another
        # currency can have a different benchmark even if it is in this country.
        copies = [(c, c.get("shared_original", c["shared"]).get("mm_rate")) for c in companies if c["currency"] == currency]
        ref, gap = _overview_rate(committees["reference"].get(currency), copies, "mm_rate",
                                  f"the 2025 {currency} reference rate", dict(company=d["name"],
                                  sheet="Lending committee", field="reference rate "+currency, year=2025))
        if gap:
            rate_gaps["reference"][currency] = gap
        taxes = [number(c["shared"].get("tau_I")) for c in d["companies"]]
        band = (min(taxes), max(taxes)) if all(x is not None for x in taxes) else None
        benchmark = {"EUR": "3-month EURIBOR", "PLN": "3-month WIBOR"}.get(d["currency"], "3-month reference rate")
        rule_rows.append([d["name"], span(band, 100, 2), f"{benchmark}: {span(ref, 100, 2, '%')}",
                          f"{span(scaled(band, ref), 1000, 1)} million {d['currency']}"])
    rule = table("Tax reduction on fully deductible interest",
                 ["Home country", "Per 100 of interest", "Reference rate, 2025 average", "Per billion of loans at reference rate"], rule_rows)
    counterparty_codes = sorted({code(p.get("country")) for d in countries for c,p,f in d["all_positions"] if code(p.get("country"))})
    cp_rows = []
    for cp in counterparty_codes:
        loans_and_deposits, funding = [], []
        for d in countries:
            selected = [(c,p) for c,p,f in d["all_positions"] if code(p.get("country")) == cp]
            for direction in ("loan", "deposit"):
                group = [(c,p) for c,p in selected if p["direction"] == direction]
                if group:
                    loans_and_deposits.append(f"{d['name']}: {len(group)} {direction}{'s' if len(group) != 1 else ''}")
                for c,p in group:
                    if direction == "loan" and cp != d["country"]:
                        basis = lender_funding(c,p)
                        if basis:
                            funding.append(basis)
        # A jurisdiction's statutory rate can be entered in any assessed
        # company's country-rate table. Lender effective tax is a different input.
        copies = []
        for c in companies:
            rates = c.get("country_rates_original", c.get("country_rates", {}))
            if cp in rates or any(code(p.get("country")) == cp for p in c["positions"]):
                copies.append((c, rates.get(cp)))
        field = "statutory tax rate " + cp
        statutory, gap = _overview_rate(committees["rates"].get(cp), copies, field,
                                        f"the 2025 statutory rate in {cp}", dict(company=copies[0][0]["name"],
                                        sheet="Ownership committee", field=field, year=2025))
        if gap:
            rate_gaps["statutory"][cp] = gap
        cp_rows.append([f"{COUNTRIES.get(cp, cp)} ({cp})", span(statutory, 100, 2, "%"),
                        "; ".join(loans_and_deposits), "; ".join(dict.fromkeys(funding)) or "—"])
    cp_table = table("Countries of the group counterparties", ["Country", "Statutory tax rate", "Positions by home country", "Loan counterparty’s funding and tax"], cp_rows)
    effects_rows = []
    for direction, labels in (("loan", ("Loans: counterparties abroad", "Loans: tax reduced at home", "Loans: tax collected abroad")),
                              ("deposit", ("Deposits: counterparties abroad", "Deposits: tax collected at home", "Deposits: tax reduced abroad"))):
        for key, label in zip(("countries", "home", "abroad"), labels):
            row = []
            for d in countries:
                e = d["effects"][direction]
                row.append((", ".join(e["countries"]) or "None") if key == "countries" else tax_percent(d["comparable_effects"][direction][key], d["tax_paid"]))
            effects_rows.append([label] + row)
    # This additional general measure uses the home tax reduction as denominator.
    # A range that includes a zero denominator has no finite percentage.
    recovered = []
    for d in countries:
        e = d["effects"]["loan"]
        reduction, abroad = scaled(e["home"], -1), interval(e["abroad"])
        share = None if not reduction or not abroad or reduction[0] <= 0 else (abroad[0]/reduction[1], abroad[1]/reduction[0])
        recovered.append(span(share, 100, 1, "%"))
    effects_rows.append(["Loans: foreign tax as a share of the home reduction"] + recovered)
    effects_table = table("† Tax consequences for the assessed companies", [TAX_PERCENT_LABEL] + country_names, effects_rows)
    tax_note = ("† Except for the final row, percentages use reported domestic current income tax, including subsidiaries taxed with the assessed companies. "
                "The numerator includes only the tax effects of companies in that denominator. "
                "A counterparty funded with borrowed money pays tax on its interest margin. The country pages give the underlying amounts, assumptions and sources.")
    for d in countries:
        if d["tax_paid"] is None:
            tax_note += f" In {d['name']}, the submitted workbooks provide no domestic current income tax amount, so these percentages cannot be calculated."
        elif d["tax_paid"] <= 0:
            tax_note += f" In {d['name']}, the reported domestic current income tax total is not positive, so these percentages cannot be calculated."
    sec2 = section("2  Tax consequences of cross-border group loans and deposits",
                   ["The reference-rate illustration assumes full deductibility. If company tax rates differ within a country, the table shows their range.", tax_note],
                   [rule, cp_table, effects_table])
    return {"document": {"title": "FiLaby overview, 2025: intra-group loans and deposits", "shared_rate_gaps": rate_gaps,
                         "intro": "This overview summarises the country " + ("page" if len(countries)==1 else "pages") + " for "
                         + " and ".join(country_names) + (", covering one listed company controlled by a multinational group."
                         if len(companies)==1 else f", covering {len(companies)} listed companies controlled by multinational groups."),
                         "sections": [sec1, sec2]}}

