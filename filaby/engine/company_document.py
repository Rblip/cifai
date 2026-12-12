"""Build the English company document in the order of the three Spain examples.

Inputs: read_company() results in thousands, the reporting currency and optional
company statement. Output: the text and tables used by publications.render().
1. Format money, rates and citations. 2. Select main positions. 3. Fill sections 1–4 and the appendix.
"""
from decimal import Decimal, ROUND_HALF_UP
import re
import unicodedata

from company import bounds, divide, scenarios, total


COUNTRY_NAMES = {"BE": "Belgium", "DE": "Germany", "ES": "Spain", "FR": "France",
                 "GB": "United Kingdom", "HU": "Hungary", "IE": "Ireland", "LU": "Luxembourg",
                 "NL": "Netherlands", "PL": "Poland", "US": "United States", "CH": "Switzerland"}
NA = "Unavailable"
OPENING_SENTENCE = "FiLaby is a CIFAI project at Humboldt-Universität zu Berlin in which teams of students assess, from published reports, the loans and deposits between listed companies and the other companies of their multinational groups."
NOT_JUDGE_SENTENCE = "The assessment does not judge whether interest rates within the group are fair; it assesses the transparency of the intra-group loans and deposits."


def number_to_words(n):
    """Convert a positive integer to words (1-20)."""
    words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
             "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
             "nineteen", "twenty"]
    try:
        return words[int(n)]
    except (ValueError, TypeError, IndexError):
        return str(n)


# 1. Convert to publication units only at display time. Show both endpoints if the
# source supports a range. Keep an unreported amount distinct from a reported zero.
def slug(text):
    ascii_name = unicodedata.normalize("NFKD", text.replace("Ł", "L").replace("ł", "l"))
    name = "".join(c if c.isascii() and c.isalnum() else "-" for c in ascii_name
                   if not unicodedata.combining(c))
    return "-".join(s for s in name.lower().split("-") if s)


def fmt(x, digits=2, factor=1, trim=False):
    interval = bounds(x)
    if interval is None:
        return NA
    def endpoint(v):
        n = (Decimal(str(v)) * Decimal(str(factor))).quantize(
            Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
        s = f"{n:,.{digits}f}"
        return s.rstrip("0").rstrip(".") if trim and digits else s
    low, high = map(endpoint, interval)
    return low if low == high else f"{low} to {high}"


def pct(x):
    return NA if bounds(x) is None else fmt(x, 2, 100, True).replace(" to ", "% to ") + "%"


def term(record):
    value = record.get("value")
    if value == "NOT_FOUND":
        return "Not found in the reports"
    return str(value) if value is not None and value != "" else NA


def refs(records):
    # Repeated input rows can point to the same page. List each page only once per document.
    by_document = {}
    for r in records:
        if r and r.get("doc_id"):
            pages = by_document.setdefault(str(r["doc_id"]), [])
            if r.get("page") is not None and str(r["page"]) not in pages:
                pages.append(str(r["page"]))
    return ". ".join(doc + (", p. " + ", ".join(pages) if pages else "")
                     for doc, pages in by_document.items())


def table(headers, rows, widths, caption=""):
    return dict(headers=headers, rows=rows, widths=widths, caption=caption)


# 2. Assign one published ID per counterparty and direction. D-153: Main positions = 
# the largest loan and the largest deposit (by year-end 2025 amount). All others go to the appendix.
# D-160: Positions that do not exist at the end of 2025 (amount 0, or NOT_FOUND noted "amount 0")
# are not listed, not counted, and do not make totals unknown.
def rank_positions(positions):
    def balance(p):
        return p["balance"].get(2025)
    
    # D-160: Filter out positions that do not exist at the end of 2025
    # (balance is 0, None, or NOT_FOUND noted "amount 0")
    def position_exists(p):
        bal = balance(p)
        # Check if balance is None or 0
        if bal is None or bal == 0:
            return False
        return True
    
    # Separate loans and deposits
    loans = [p for p in positions if p["direction"] == "loan" and position_exists(p)]
    deposits = [p for p in positions if p["direction"] == "deposit" and position_exists(p)]
    
    # Sort each by 2025 balance descending
    loans_sorted = sorted(loans, key=lambda p: (balance(p) is None, -(balance(p) or 0), p["id"]))
    deposits_sorted = sorted(deposits, key=lambda p: (balance(p) is None, -(balance(p) or 0), p["id"]))
    
    # Assign labels
    labels = {}
    for i, p in enumerate(loans_sorted, 1):
        labels[p["id"]] = f"L{i}"
    for i, p in enumerate(deposits_sorted, 1):
        labels[p["id"]] = f"D{i}"
    
    # Main positions: largest loan and largest deposit (if they exist and have valid balances)
    main_positions = []
    if loans_sorted and balance(loans_sorted[0]) is not None:
        main_positions.append(loans_sorted[0])
    if deposits_sorted and balance(deposits_sorted[0]) is not None:
        main_positions.append(deposits_sorted[0])
    
    # Smaller positions: all others
    smaller_positions = []
    if len(loans_sorted) > 1:
        smaller_positions.extend(loans_sorted[1:])
    if len(deposits_sorted) > 1:
        smaller_positions.extend(deposits_sorted[1:])
    
    # Sort main positions by balance descending for consistent ordering
    main_positions.sort(key=lambda p: (balance(p) is None, -(balance(p) or 0), p["id"]))
    smaller_positions.sort(key=lambda p: (balance(p) is None, -(balance(p) or 0), p["id"]))
    
    return (main_positions, smaller_positions, labels)


# 3. Use the same sections and published measures as the worked examples. Detailed
# course tests (e.g. returns required on investment) belong in the staff comparison.
def company_document(c, statement=None):
    year, name, cur = c["year"], c["name"], c["currency"]
    now, par, shared = c["annual"][year], c["parameters"], c["shared"]
    home = COUNTRY_NAMES.get(c["country"], c["country"])
    main, smaller, labels = rank_positions(c["positions"])
    entry = {(r["var"], r["item"], r["year"]): r for r in c["values"]}
    def val(var):
        return entry.get((var, None, year), {}).get("value")
    def source(*variables):
        return refs([entry.get((var, None, year)) for var in variables])
    def millions(x, digits=2):
        return NA if bounds(x) is None else f"{cur} {fmt(x, digits, 0.001, True)} million"

    # NI is in thousands. NI / basic EPS gives the implied number of shares in thousands.
    eps, price = now["eps"], shared.get("price")
    shares = divide(now["NI"], eps)
    if shares is not None and shares <= 0:
        shares = None
    def per_share(x):
        return scenarios(lambda v, s: v / s, x, shares)
    # D-153: Add "About this document" text
    about_text = (f"Section 1 reports the company's own figures beside its largest loan from and its largest deposit with a group counterparty; "
                 f"section 2, the break-even stake test for the largest loan from abroad (or the largest loan, if none is from abroad); "
                 f"section 3, the terms and sources of both; "
                 f"section 4, any information the company wants to add; the appendix, the other loans and deposits and the company figures used, with their sources.")
    
    # D-172: Add opening sentence and does not judge
    intro = [OPENING_SENTENCE, ""] + [NOT_JUDGE_SENTENCE, ""] + [about_text, ""] + [f"Listed in {home}. Parent company: {c['parent'] or NA} "
             f"({COUNTRY_NAMES.get(c['parent_country'], c['parent_country'] or NA)}). "
             f"The group holds {pct(c['stake'])} of the outstanding shares. Reporting currency: {cur}."]
    if shares is not None:
        intro.append(f"Per-share amounts use {fmt(shares, 2, 0.001, True)} million shares, "
                     "implied by net income and basic earnings per share.")
    summary = []
    for kind, symbol in [("loan", "S"), ("deposit", "C")]:
        if any(p["direction"] == kind for p in c["positions"]):
            balance = now[symbol]
            position = "owed to the group" if kind == "loan" else "on deposit with the group"
            summary.append(f"At year-end the company had {millions(balance)} {position}, "
                           f"or {cur} {fmt(per_share(balance))} per share.")
            if kind == "loan" and divide(per_share(balance), eps) is not None:
                summary.append(f"The amount owed was {fmt(divide(per_share(balance), eps), 1)} times basic earnings per share.")
    if now["S"] is not None and c["annual"][2024]["S"] is not None:
        change = now["S"] - c["annual"][2024]["S"]
        if change:
            amount_in_ebitda = divide(abs(change), now["EBITDA"])
            scale = (f", or {fmt(amount_in_ebitda, 1)} times EBITDA" if amount_in_ebitda is not None
                     and now["EBITDA"] > 0 else "")
            summary.append(f"Group loans {'rose' if change > 0 else 'fell'} by {millions(abs(change))}{scale} in {year}.")
            prior, earlier = c["annual"][year-1]["S"], c["annual"][year-2]["S"]
            if earlier is not None and prior != earlier:
                movement = "rose" if prior > earlier else "fell"
                summary.append(f"In {year-1}, group loans {movement} by {millions(abs(prior-earlier))}.")
    if c["results"].get("D1") is not None and any(p["direction"] == "loan" for p in main):
        # D-172: Changed wording to match reference
        # Use the label of the largest loan
        loans = [p for p in main if p["direction"] == "loan"]
        if loans:
            loan_label = labels.get(loans[0]["id"], loans[0]["id"])
        else:
            loan_label = "L1"
        # Use "it" if there's only one main position
        use_it = len(main) == 1
        subject = "it" if use_it else loan_label
        summary.append(f"We estimate that deducting the interest on {loan_label} saves {subject} about {millions(c['results']['D1'], 1)} of corporate income tax a year")
    
    # D-153: Add "Not found in..." sentence if applicable
    not_found_items = []
    # Check if purpose was not found (none stated, NOT_FOUND, or empty)
    valid_purposes = [p for p in c["purposes"].values() if p.get("value") and str(p["value"]).lower() not in ("none stated", "not_found", "")]
    if not valid_purposes:
        not_found_items.append("a stated purpose of the loans")
    # Check if terms (ending_early, sale) were not found for L1
    if main:
        l1 = [p for p in main if p["direction"] == "loan"]
        if l1:
            l1_pos = l1[0]
            if l1_pos.get("terms", {}).get("ending_early", {}).get("value") == "NOT_FOUND":
                # D-173: changed from "ended" to "repaid"
                not_found_items.append("whether L1 can be repaid early")
            if l1_pos.get("terms", {}).get("sale", {}).get("value") == "NOT_FOUND":
                parent_name = c.get("parent") or "the parent"
                not_found_items.append(f"what happens to L1 if {parent_name} sells its stake")
    if not_found_items:
        not_found_sentence = f"Not found in the annual reports 2022–2025 and the company's announcements: " + "; ".join(not_found_items) + "."
        summary.append(not_found_sentence)
    
    if summary:
        intro.append("In short. " + " ".join(summary))

    assessment = []
    def add_line(label, per, basis):
        if bounds(per) is None:
            reported_per = NA
        else:
            precision = 3 if any(0 < abs(v) < 0.1 for v in bounds(per)) else 2
            reported_per = cur + " " + fmt(per, precision)
        
        # D-153: Per euro of earnings; if EPS ≤ 0, show "n.a. (loss)"
        if eps is not None and bounds(eps) is not None and bounds(eps)[0] <= 0:
            per_euro = "n.a. (loss)" if bounds(per) is not None else NA
        else:
            per_euro = fmt(scenarios(lambda v, e: v/e, per, eps))
        
        assessment.append([label, reported_per, per_euro, basis])
    add_line("Basic earnings per share", eps, "Reported. " + source("eps"))
    add_line("Share price at year-end", price, "Reported in the growth committee inputs.")
    growth = c["results"].get("A1")
    growth_warnings = c["growth_screen"]
    # D-153: Convert growth warnings to specific messages
    warning_messages = []
    for warning in growth_warnings or []:
        if "earnings yield is at least the cost of equity" in warning:
            r_val = par.get("r")
            r_str = f"{r_val:.1%}" if r_val is not None else "unknown"
            warning_messages.append(f"n.a.: at our estimated cost of equity of {r_str}, the share price contains no value from growth")
        elif "2025 net income is below half" in warning:
            warning_messages.append("n.a.: 2025 net income was unusually low (below half the 2022–2024 average); the share price may reflect an expected recovery, not value from growth")
        elif "domination agreement" in warning:
            parent_name = c.get("parent") or "the parent"
            warning_messages.append(f"n.a.: a domination agreement with {parent_name} sets what the other shareholders receive; the price follows the agreement, not the company's growth")
    growth_basis = " ".join(warning_messages) if warning_messages else f"Estimated at an annual cost of equity of {pct(par.get('r'))}."
    add_line("Value from growth", None if growth_warnings else growth, growth_basis)
    add_line("External borrowings at year-end", per_share(val("debt_external")),
             f"Reported. {millions(val('debt_external'))}. {source('debt_external')}")
    
    # D-153: Add total rows and "of which L1" rows
    # Section 1 rows: total + of-which only with more than one position; single positions are listed individually
    all_loans = [p for p in c["positions"] if p["direction"] == "loan"]
    all_deposits = [p for p in c["positions"] if p["direction"] == "deposit"]
    loans = [p for p in main if p["direction"] == "loan"]
    deposits = [p for p in main if p["direction"] == "deposit"]
    
    # Group loans: single position vs multiple
    if len(all_loans) > 1:
        # Multiple loans: show totals and of-which, not individual positions
        total_loans_balance = total(p["balance"][year] for p in all_loans)
        total_loans_interest = total(p["interest"] for p in all_loans)
        total_loans_tax_home = total(p["tax_home"] for p in all_loans)
        
        add_line("Group loans owed, end of 2025", per_share(total_loans_balance),
                 f"Reported. {millions(total_loans_balance)}.")
        
        if loans:
            largest_loan = max(loans, key=lambda p: bounds(p["balance"][year])[0] if bounds(p["balance"][year]) else 0)
            add_line(f"of which {labels[largest_loan['id']]}, the largest", per_share(largest_loan["balance"][year]),
                     f"Reported. {millions(largest_loan['balance'][year])}.")
        
        add_line("Interest on group loans, a year", per_share(total_loans_interest),
                 f"Reported. {millions(total_loans_interest)}.")
        
        rate = c["tax_rate"]
        add_line("Corporate income tax reduced on interest paid (all loans)", per_share(total_loans_tax_home),
                 f"Estimated at {pct(rate)}. {millions(total_loans_tax_home, 1)}.")
    elif len(all_loans) == 1:
        # Single loan: show individual position
        p = all_loans[0]
        label = labels[p["id"]]
        add_line(f"Group loans owed ({label}), end of 2025", per_share(p["balance"][year]),
                 f"Reported. {millions(p['balance'][year])}.")
        
        interest_basis = f"{p['interest_basis']}. {millions(p['interest'])}."
        if p.get("rate") is not None and p.get("average") is not None:
            interest_basis += f" {pct(p['rate'])} on an average balance of {millions(p['average'])} in {year}."
        add_line(f"Interest on {label}, a year", per_share(p["interest"]), interest_basis)
        
        rate = c["tax_rate"]
        # D-173: changed from "reduced" to "saved"
        add_line(f"Corporate income tax saved by deducting that interest, a year", per_share(p["tax_home"]),
                 f"Estimated at {pct(rate)}. {millions(p['tax_home'], 1)}.")
    
    # Group deposits: single position vs multiple
    if len(all_deposits) > 1:
        # Multiple deposits: show totals and of-which, not individual positions
        total_deposits_balance = total(p["balance"][year] for p in all_deposits)
        total_deposits_interest = total(p["interest"] for p in all_deposits)
        total_deposits_tax_home = total(p["tax_home"] for p in all_deposits)
        
        add_line("Group deposits held, end of 2025", per_share(total_deposits_balance),
                 f"Reported. {millions(total_deposits_balance)}.")
        
        if deposits:
            largest_deposit = max(deposits, key=lambda p: bounds(p["balance"][year])[0] if bounds(p["balance"][year]) else 0)
            add_line(f"of which {labels[largest_deposit['id']]}, the largest", per_share(largest_deposit["balance"][year]),
                     f"Reported. {millions(largest_deposit['balance'][year])}.")
        
        add_line("Interest on group deposits, a year", per_share(total_deposits_interest),
                 f"Reported. {millions(total_deposits_interest)}.")
        
        rate = shared.get("tau_B")
        add_line("Corporate income tax on interest earned (all deposits)", per_share(total_deposits_tax_home),
                 f"Estimated at {pct(rate)}. {millions(total_deposits_tax_home, 1)}.")
    elif len(all_deposits) == 1:
        # Single deposit: show individual position
        p = all_deposits[0]
        label = labels[p["id"]]
        add_line(f"Deposits with group counterparties ({label}), end of 2025", per_share(p["balance"][year]),
                 f"Reported. {millions(p['balance'][year])}.")
        
        interest_basis = f"{p['interest_basis']}. {millions(p['interest'])}."
        if p.get("rate") is not None and p.get("average") is not None:
            interest_basis += f" {pct(p['rate'])} on an average balance of {millions(p['average'])} in {year}."
        add_line(f"Interest earned on {label}, a year", per_share(p["interest"]), interest_basis)
        
        rate = shared.get("tau_B")
        add_line(f"Corporate income tax on that interest, a year", per_share(p["tax_home"]),
                 f"Estimated at {pct(rate)}. {millions(p['tax_home'], 1)}.")
    
    for p in sorted(main, key=lambda p: (p["direction"] != "loan", labels[p["id"]])):
        loan = p["direction"] == "loan"
        label = labels[p["id"]]
        add_line(("Loan owed" if loan else "Deposit held") + f" at year-end ({label})",
                 per_share(p["balance"][year]), "Reported. " + millions(p["balance"][year]) + ".")
        interest_basis = f"{p['interest_basis']}. {millions(p['interest'])}."
        if p.get("rate") is not None and p.get("average") is not None:
            interest_basis += (f" {pct(p['rate'])} on an average balance of {millions(p['average'])} "
                               f"in {year}.")
        add_line(("Interest paid" if loan else "Interest earned") + f" in {year} ({label})",
                 per_share(p["interest"]), interest_basis)
        rate = c["tax_rate"] if loan else shared.get("tau_B")
        add_line(("Corporate income tax reduced on interest paid" if loan else
                  "Corporate income tax on interest earned") + f" ({label})", per_share(p["tax_home"]),
                 f"Estimated at {pct(rate)}. {millions(p['tax_home'], 1)}.")
    add_line("Dividends paid", per_share(val("dividends_paid")), "Reported. " + source("dividends_paid"))
    net_debt = ("net cash of " + millions(-now["NFD"]) if now.get("NFD") is not None and now["NFD"] < 0
                else fmt(now.get("ND/EBITDA"), 1) + " times EBITDA")
    a_notes = [f"Net debt at year-end. The company had {net_debt}. The group's net debt was "
               f"{fmt(par.get('grpND'), 1)} times EBITDA.",
               "Value from growth is the share price less basic earnings per share divided by the cost of equity.",
               "Per euro of earnings: the amount per share divided by earnings per share (EPS)."]
    sections = [dict(heading="1   Assessment results", tables=[table(
        [str(year), "Per share", f"Per {cur} 1 of earnings", "Basis"], assessment, [40, 13, 14, 33])],
        notes=a_notes)]

    all_loans = [p for p in c["positions"] if p["direction"] == "loan"]
    loans = [p for p in all_loans if p.get("is_c1")]
    non_c1_loan_labels = [labels[p["id"]] for p in all_loans if not p.get("is_c1")]
    stake_rows, assumptions = [], []
    for p in sorted(loans, key=lambda p: labels[p["id"]]):
        label = labels[p["id"]]
        threshold = pct(p["break_even"])
        interval = bounds(p["break_even"])
        if interval and interval[0] > 1:
            threshold = "above 100% (not reached at any stake)"
        if p.get("break_even_note"):
            conditional = pct(p.get("break_even_if_deductible"))
            threshold = f"{conditional} if fully deductible. {p['break_even_note']}"
        result = {"above": "Yes", "below": "No", "equal": "No change", "unknown": "Not known"}.get(
            p["outcome"], "Not known")
        stake_rows.append([label, pct(c["stake"]), fmt(c["tax_rate"], 1, 100, True),
                           fmt(p["lender_tax"], 1, 100, True), threshold, result])
        assumptions.append(f"{label}. {p['lender_tax_basis']}. Group ownership of the counterparty: "
                           f"{pct(p['owner_share'])} ({p['owner_share_basis']}).")
    if loans:
        assumptions.insert(0, "The break-even stake equals the group's share of the counterparty's tax on "
                           "the interest, divided by the tax the borrowing company saves on that interest.")
    note_text = ""
    if non_c1_loan_labels:
        # D-21: Use plural for multiple loans and proper conjunction
        if len(non_c1_loan_labels) == 1:
            loan_str = non_c1_loan_labels[0]
            note_text = f"The test covers the largest loan; the other group loan, {loan_str}, is listed in the appendix."
        else:
            # For 2+ items, join with commas and 'and' before the last
            loan_str = ", ".join(non_c1_loan_labels[:-1]) + " and " + non_c1_loan_labels[-1]
            note_text = f"The test covers the largest loan; the other group loans, {loan_str}, are listed in the appendix."
    sections.append(dict(heading="2   The break-even stake test",
        paragraphs=["The loan lowers the group's tax when its ownership stake in the borrower exceeds the "
                    "break-even stake. The table shows the estimated tax per 100 of annual interest. " + note_text
                    if loans else "The workbook records no loans from group counterparties."],
        tables=[table(["Loan", "Group's stake", "Tax saved by borrower per 100", "Tax paid by counterparty per 100",
                       "Break-even group stake", "Lowers group tax?"], stake_rows, [7, 13, 21, 21, 24, 14])] if loans else [],
        notes=assumptions))

    def position_table(items):
        rows = []
        for p in items:
            pid = p["id"]
            pos_refs = [r for r in c["values"] if r["var"] in ("pos_end", "int_group") and r["item"] == pid]
            pos_refs.extend(p["terms"].values())
            amt = " / ".join(f"{y}: {fmt(p['balance'].get(y), 2, 0.001, True)}" for y in range(2021, 2026))
            early = term(p["terms"]["ending_early"])
            sale = term(p["terms"]["sale"])
            rows.append([labels[pid], f"{p['name']} ({p['country'] or NA})", amt,
                         fmt(per_share(p["balance"][year])), term(p["terms"]["rate"]),
                         fmt(p["interest"], 2, 0.001, True), term(p["terms"]["maturity"]),
                         f"Early: {early}. Sale: {sale}.", refs(pos_refs) or NA])
        return table(["ID", "Group counterparty", f"Year-end balance ({cur} m)", f"Per share ({cur})",
                      "Rate per year", f"Interest ({cur} m)", "Maturity or notice",
                      "Other terms", "Source"], rows, [4, 15, 16, 7, 10, 8, 10, 15, 15])
    
    # Helper function to calculate per euro of earnings
    def calc_per_euro(per):
        if eps is not None and bounds(eps) is not None and bounds(eps)[0] <= 0:
            return "n.a. (loss)" if bounds(per) is not None else NA
        else:
            return fmt(scenarios(lambda v, e: v/e, per, eps))
    
    # Appendix table with per euro of earnings column
    def appendix_table(positions):
        rows = []
        for p in positions:
            pid = p["id"]
            pos_refs = [r for r in c["values"] if r["var"] in ("pos_end", "int_group") and r["item"] == pid]
            pos_refs.extend(p["terms"].values())
            # D-153: Per euro of earnings for appendix table
            per_euro = calc_per_euro(per_share(p["balance"][year]))
            rows.append([labels[pid], f"{p['name']} ({p['country'] or NA})",
                         millions(p["balance"][year]), fmt(per_share(p["balance"][year])),
                         per_euro, term(p["terms"]["rate"]), refs(pos_refs) or NA])
        return table(["ID", "Group counterparty", f"Amount, end of {year}", f"Per share ({cur})",
                      "Per euro of earnings", "Interest rate, a year", "Source"], rows, [4, 20, 12, 10, 20, 15, 19])
    
    details = []
    for y, purpose in c["purposes"].items():
        if purpose.get("value") and str(purpose["value"]).lower() not in ("none stated","not_found"):
            # Check if there's a rise
            prev_annual = c["annual"].get(y-1)
            curr_annual = c["annual"].get(y)
            if prev_annual and curr_annual and prev_annual.get("S") is not None and curr_annual.get("S") is not None:
                rise = curr_annual["S"] - prev_annual["S"]
                if rise > 0:
                    amount = millions(rise)
                    loans = [p for p in c["positions"] if p["direction"] == "loan"]
                    if loans:
                        main_loan = max(loans, key=lambda p: p["balance"].get(2025) or 0)
                        loan_label = labels.get(main_loan["id"], main_loan["id"])
                        quote_val = purpose.get("quote", "")
                        ref = refs([purpose])
                        details.append(f'Purpose: The increase of {loan_label} in {y}, {amount}: "{quote_val}" ({ref}).')
                        continue
            # If no rise or no loan, use the value field
            phrase = term(purpose)
            if purpose.get("quote"):
                phrase += f' (“{purpose["quote"]}”)'
            details.append(f"Purpose: {phrase}. {refs([purpose])}")
    for y in range(2022, 2026):
        a = c["annual"][y]
        prev = c["annual"][y-1]
        if a["S"] is None or prev["S"] is None or a["S"] <= prev["S"]:
            continue
        change = millions(a["S"]-prev["S"])
        if a["label"] in ("P", "M"):
            dividends = [entry.get(("dividends_paid", None, k), {}).get("value")
                         for k in range(2022, 2026) if k != y]
            current = entry.get(("dividends_paid", None, y), {}).get("value")
            multiple = divide(current, sum(dividends)/3) if None not in dividends else None
            if multiple is not None:
                # Format multiple as whole number in words
                multiple_int = int(round(multiple)) if multiple is not None else None
                multiple_words = number_to_words(multiple_int) if multiple_int is not None else None
                details.append(f"In the same year as the rise of {y}, the company paid a dividend "
                               f"{multiple_words} times the usual one")
        if a["label"] in ("I", "M"):
            acquisitions = entry.get(("acquisitions", None, y), {}).get("value")
            if acquisitions is not None and acquisitions > 0:
                details.append(f"in the same year as the rise of {y}, it bought another business.")
    for p in main:
        if p.get("joint"):
            details.append(f"{labels[p['id']]}: the report gives joint interest of "
                           f"{millions(abs(entry[('int_group', p['id'], year)]['value']))}."
                           if entry.get(("int_group", p["id"], year), {}).get("value") is not None else
                           f"{labels[p['id']]}: interest is reported jointly.")
    searches = {str(r["note"]).strip() for p in main for r in p["terms"].values()
                if r.get("value") == "NOT_FOUND" and r.get("note")}
    if searches:
        details.append("Sources searched for unreported terms: " + ". ".join(sorted(searches)))
    if not main:
        details.append("The workbook records no main group positions.")
    # D-153: Add table note for Other terms column
    # D-173: changed from "end" to "repaid"
    details.insert(0, "Other terms: whether the position can be repaid early, and what happens to it if the company is sold.")
    cash_per_share = per_share(now.get("cash"))
    cash_detail = f", or {cur} {fmt(cash_per_share)} per share" if cash_per_share is not None else ""
    details.append(f"Cash and cash equivalents at year-end: {millions(now.get('cash'))}{cash_detail}. {source('cash_end')}")
    # Build section 3 paragraphs
    section3_paragraphs = []
    if main:
        section3_paragraphs.append("Main positions are the largest loan and the largest deposit by year-end 2025 amount.")
    
    # Add purpose paragraph - general rules, no company names, no "none stated"
    purpose_texts = []
    for y, purpose in c["purposes"].items():
        value = purpose.get("value")
        # A purpose of "none stated", NOT_FOUND, or empty is no purpose
        if value and value not in ("none stated", "NOT_FOUND"):
            # Check if there's a rise in group loans in this year
            prev_annual = c["annual"].get(y-1)
            curr_annual = c["annual"].get(y)
            if prev_annual and curr_annual and prev_annual.get("S") is not None and curr_annual.get("S") is not None:
                rise = curr_annual["S"] - prev_annual["S"]
                if rise > 0:
                    # Format purpose with loan label and amount
                    amount = millions(rise)
                    # Get the largest loan label
                    loans = [p for p in c["positions"] if p["direction"] == "loan"]
                    if loans:
                        main_loan = max(loans, key=lambda p: p["balance"].get(2025) or 0)
                        loan_label = labels.get(main_loan["id"], main_loan["id"])
                        quote = purpose.get("quote", "")
                        ref = refs([purpose])
                        purpose_text = f"The increase of {loan_label} in {y}, {amount}: \"{quote}\" {ref}."
                        purpose_texts.append(purpose_text)
                        continue
            # If no rise or no loan, use the value field
            purpose_texts.append(f"{value}. {refs([purpose])}")
    if purpose_texts:
        section3_paragraphs.append("Purpose stated by the company. " + " ".join(purpose_texts))

    
    # D-153: Terms paragraph - state what is found, then "Not found: ..." for missing terms
    terms_found = []
    terms_not_found = []
    # Use "it" instead of label if there's only one main position
    use_it = len(main) == 1
    label_it = "it" if use_it else labels.get(main[0]["id"]) if main else "it"
    
    for p in main:
        # Maturity
        maturity = p["terms"].get("maturity") or {}
        if maturity.get("value") not in (None, "", "NOT_FOUND"):
            terms_found.append(f"{labels[p['id']]} is {term(maturity)}")
        else:
            terms_not_found.append(f"the maturity of {labels[p['id']]}")
        # Early repayment
        early = p["terms"].get("ending_early") or {}
        if early.get("value") not in (None, "", "NOT_FOUND"):
            terms_found.append(f"{labels[p['id']]}: early repayment or withdrawal: {term(early)}")
        else:
            # D-173: changed from "ended" to "repaid"
            terms_not_found.append(f"whether {label_it} can be repaid early")
        # Sale/change of control
        sale = p["terms"].get("sale") or {}
        if sale.get("value") not in (None, "", "NOT_FOUND"):
            terms_found.append(f"{labels[p['id']]}: change of control: {term(sale)}")
        else:
            parent_name = c.get("parent") or "the parent"
            terms_not_found.append(f"what happens to {label_it} if {parent_name} sells its stake")
    
    # Build terms paragraph
    if terms_found and terms_not_found:
        # Add "and" before the last not found item
        if len(terms_not_found) > 1:
            terms_not_found[-1] = "and " + terms_not_found[-1]
        terms_text = "Maturity and other terms. " + "; ".join(terms_found) + ". Not found: " + ", ".join(terms_not_found) + "."
    elif terms_found:
        terms_text = "Maturity and other terms. " + "; ".join(terms_found) + "."
    elif terms_not_found:
        terms_text = "Maturity and other terms. Not found: " + ", ".join(terms_not_found) + "."
    else:
        terms_text = "Maturity and other terms."
    section3_paragraphs.append(terms_text)
    
    sections.append(dict(heading="3   The largest loan and deposit, and sources",
        paragraphs=section3_paragraphs,
        tables=[position_table(main)] if main else [], notes=details))

    comment_paragraphs = ["No company statement was supplied for this document."]
    if statement is not None:
        required = ("text", "function", "date")
        if not isinstance(statement, dict) or any(not isinstance(statement.get(k), str) or
                                                  not statement[k].strip() for k in required):
            raise ValueError(f"{name}: company statement requires text, function and date.")
        if len(statement["text"].split()) > 500:
            raise ValueError(f"{name}: company statement exceeds the 500-word limit.")
        comment_paragraphs = statement["text"].split("\n\n") + [
            f"Submitted by {name}, {statement['function']}, on {statement['date']}."]
    sections.append(dict(heading="4   Information from the company", new_page=True, paragraphs=comment_paragraphs))

    # Convert internal representation to new v0.62 wording
    usable_value = now.get("usable")
    if usable_value == "usable":
        deduction_detail = "yes: saves tax"
    elif usable_value == "doubtful":
        deduction_detail = "not certain: may not save tax"
    else:
        deduction_detail = NA
    if shared.get("limit_ratio") is not None:
        deduction_detail += f". Interest limit: {pct(shared['limit_ratio'])} of EBITDA"
        if shared.get("limit_threshold") is not None:
            deduction_detail += f" or {millions(shared['limit_threshold'])}, whichever is higher"
        deduction_detail += "."
    figures = [["Basic earnings per share", f"{cur} {fmt(eps)}", source("eps")],
               ["Dividends paid", millions(val("dividends_paid")), source("dividends_paid")],
               ["Cash and cash equivalents", millions(now.get("cash")), source("cash_end")],
               ["External borrowings", millions(val("debt_external")), source("debt_external")],
               ["Year-end share price", f"{cur} {fmt(price)}", "Growth committee, share price"],
               ["EBITDA", millions(now.get("EBITDA")), source("ebitda") or source("ebit", "da")],
               ["Domestic current income tax", millions(c["tax_paid"]), refs([c["tax_paid_source"]])],
               ["Interest deduction", deduction_detail, source("cur_tax", "int_expense_total", "int_income_total")],
               ["Group net debt in years of EBITDA", fmt(par.get("grpND"), 1), source("grp_nd_ebitda")]]
    agreement = next((r for k,r in c["entities"].items() if k.startswith("agreement with")), {})
    figures.append(["Agreement with the parent", term(agreement), refs([agreement])])
    if loans:
        source_records = [r for r in c["values"] if r["var"].startswith("cp_") and r["year"] == year]
        figures.append(["Funding and tax of the main lender", f"Equity-funded share: {pct(par.get('theta'))}. "
                        f"Tax on profit: {pct(par.get('tauL'))}.", refs(source_records)])
    # Add deduction row to company figures
    usable_value = now.get("usable")
    saves_tax_value = now.get("savesTax")
    if usable_value == "doubtful" or saves_tax_value == "may not save tax":
        deduction_text = "not certain: may not save tax"
    elif usable_value == "usable" or saves_tax_value == "saves tax":
        deduction_text = "yes: the company pays corporate income tax, and its interest is below the legal cap (30% of EBITDA)"
    else:
        deduction_text = usable_value or "Unavailable"
    # D-172: changed from "reduce" to "save"
    figures.append(["Does deducting the interest save tax in 2025?", deduction_text, source("cur_tax", "int_expense_total", "int_income_total")])
    
    sections.append(dict(heading="Appendix   Other loans and deposits",
        paragraphs=[] if smaller else ["There are no smaller positions to list."],
        tables=([appendix_table(smaller)] if smaller else []) +
               [table(["Company figure", "Value", "Source"], figures, [36, 26, 38])],
        notes=["Group means a parent and the companies it controls. EBITDA means earnings before interest, "
               "taxes, depreciation and amortisation. Cost of equity is the return investors expect on shares of comparable risk."]))
    return dict(title=f"{name}, {year}", intro=intro, sections=sections)

