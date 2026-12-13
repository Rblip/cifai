"""Build the country and overview web pages in the Spain worked-example layout.

Inputs are calculator country records and its overview document. Outputs are web
documents with ordered paragraphs, notes and tables, including the workbook
inputs that prevent a result from being published.
1. Trace missing inputs to the position, company and field.
2. Build the three country sections, including disclosure and access tables.
3. Build the two overview sections without summing different currencies.
"""
from collections import Counter
import re

from country import (COUNTRIES, TAX_PERCENT_LABEL, _booking, _net_for_print, _publication_id, _tax_interest, code,
                     cross_border_scope_gaps, disclosure_text, interval, scaled, span, table)
from company_document import fmt as format_amount
from web_reference_layout import report_layout
from chart_html import build_html


GLOSSARY = ("Terms used. A group consists of a parent company and the companies it controls. A deposit "
            "is cash placed with another group company, often through a cash pool. EBITDA is earnings "
            "before interest, tax, depreciation and amortisation. The break-even group stake is the "
            "smallest ownership share at which a group loan lowers the group’s tax.")
LOANS, DEPOSITS = "Loans from group counterparties abroad", "Deposits with group counterparties abroad"
COUNTERPARTIES = "Countries of the group counterparties"
YEARS = range(2022, 2026)
OPENING_SENTENCE = "FiLaby is a CIFAI project at Humboldt-Universität zu Berlin in which teams of students assess, from published reports, the loans and deposits between listed companies and the other companies of their multinational groups."
# D-168: the pilot label, one sentence after the project description
PILOT_SENTENCE = ("The 2025 assessment is a pilot: the method is applied for the first time and may be revised after "
                  "the comments of the companies assessed.")
OPENING_SENTENCE = OPENING_SENTENCE + " " + PILOT_SENTENCE
NOT_JUDGE_SENTENCE = "The assessment does not judge whether interest rates within the group are fair; it assesses the transparency of the intra-group loans and deposits."

# D-177: Rate ladder constants
LADDER_HEADING = "3 Tax: how much of the borrowing company must the group own?"
LADDER_P1 = (
    "A company that borrows from its group deducts the interest from its taxable profit, so its corporate income tax "
    "falls. That tax saving goes to all its shareholders, so the group gets only its own share of it. The group lender "
    "pays tax on the interest, and that tax falls on the group alone. The loan lowers the group's tax only if the group "
    "owns more than the break-even stake: the tax on the interest divided by the tax saving at home.")
LADDER_P2 = (
    "How much tax a group lender pays on the interest depends on the tax rules of its country and on how it is "
    "financed: a lender funded with its own capital is taxed on all the interest; one funded with borrowed money pays "
    "tax only on its margin, the difference between the interest it earns and the interest it pays. Each row is "
    "therefore a scenario for how much tax the lender pays on 100 of interest; the countries listed are those of the "
    "group counterparties abroad whose country is known. The shaded part "
    "shows the stakes at which the group would gain; a company's line crossing a shaded bar: the group would gain, "
    "elsewhere it would lose.")
LADDER_NOTE = (
    "In bold: the country of a known group lender to a company in that country. ≈: full rate on interest income near "
    "the row's level. Assumed throughout: every loan and deposit is on market terms (at arm's length), its interest "
    "deductible in full. The lender is assumed to be owned in full by the group. Not included: withholding tax on "
    "interest. Companies without group loans are not shown.")


def plural(n, singular, multiple=None):
    return f"{n} {singular if n == 1 else multiple or singular + 's'}"


def base_text(companies):
    """Return the base text for the percentage column heading.
    D-170: Each block's % is of the current tax of the companies concerned.
    Returns text like "of [Company]'s" or "of the [n] companies'".
    """
    if not companies:
        return ""
    company_list = sorted(companies)
    if len(company_list) == 1:
        return f"of {company_list[0]}'s"
    else:
        # For multiple companies, use "of the {n} companies'"
        # where n is in words
        number_words = {2: "two", 3: "three", 4: "four", 5: "five"}.get(len(company_list), plural(len(company_list), "company"))
        if isinstance(number_words, str) and number_words.endswith("s"):
            # already plural
            return f"of the {number_words}'"
        else:
            return f"of the {number_words} companies'"


def unique(refs):
    return list({tuple(sorted(ref.items())): ref for ref in refs}.values())


def ref(c, sheet, field, p=None, year=None, cell=None, category=None):
    result = {"company": c["name"], "sheet": sheet, "field": field}
    if p:
        result["position"] = p["id"]
    if year is not None:
        result["year"] = year
    if sheet == "Values":
        item = "C1" if field.startswith("cp_") else p["id"] if p else None
        found = next((v for v in c["values"] if v["var"] == field and v.get("item") == item
                      and v.get("year") == year), {})
        if found.get("row"):
            cell = f"L{found['row']}"
        if str(found.get("printed", "")).upper() == "NOT_FOUND":
            category = category or "not_found"
    if sheet == "Positions" and p and p["id"][1:].isdigit():
        column = {"name": "B", "country": "C", "booking_entity": "F"}.get(field)
        if column:
            cell = column + str(5 + int(p["id"][1:]))
    if cell:
        result["cell"] = cell
    if category:
        result["category"] = category
    return result


def detail(text, reason, refs, trace_only=False, trace_role=None):
    cell = {"text": text, "reason": reason, "causes": unique(refs)}
    if trace_only:
        cell["trace_only"] = True
    if trace_role:
        cell["trace_role"] = trace_role
    return cell


def shown(value, reason, refs):
    return detail("not known", reason, refs) if "not known" in str(value) or "Unavailable" in str(value) else value


def block(kind, content, refs=()):
    if kind == "table":
        return {"type": kind, "table": content}
    result = {"type": kind, "text": content}
    if refs:
        result.update(causes=unique(refs))
    return result


def section(heading, blocks):
    return {"heading": heading, "blocks": blocks,
            "paragraphs": [b["text"] for b in blocks if b["type"] == "paragraph"],
            "notes": [b["text"] for b in blocks if b["type"] == "note"],
            "tables": [b["table"] for b in blocks if b["type"] == "table"]}


def document(kind, title, intro, sections):
    # Match each table to its corresponding reference, including the second
    # five-column disclosure table. Overview headers grow with the cohort. Keep
    # the reference's first-column width and share the remaining width among
    # the actual countries instead of inserting columns for unassessed countries.
    for sec,template in zip(sections, report_layout(kind)["sections"]):
        for tbl,original in zip(sec["tables"],template["tables"]):
            count = len(tbl["headers"])
            widths = original["widths"]
            tbl["widths"] = list(widths) if count==len(widths) else [widths[0]] + [(100-widths[0])/(count-1)]*(count-1)
            if len(tbl["rows"])==len(original["row_kinds"]):
                tbl["row_kinds"] = list(original["row_kinds"])
                for row_index, current in enumerate(tbl["rows"]):
                    # Keep the worked example's bold section labels. The
                    # generated report supplies all words shown in the table.
                    first = original["styled_starts"].get(str(row_index))
                    if first and isinstance(current[0],str):
                        if current[0].startswith(first["text"]):
                            suffix = current[0][len(first["text"]):]
                            runs = [dict(first)] + ([{"text":suffix,"style":"plain"}] if suffix else [])
                            current[0] = {"text":current[0],"runs":runs}
                tbl["spans"] = {key: count if value==len(widths) else value for key,value in original["spans"].items()}
            else:
                tbl["row_kinds"] = [""]*len(tbl["rows"])
                tbl["spans"] = {}
    return {"title":title,"intro":intro,"sections":sections}


# 1. Restrict tax attribution to the same population as the financial calculation.
# Missing countries matter when no cross-border subtotal could be identified.
def position_refs(c, p, field):
    if field in ("country", "name", "booking_entity"):
        return [ref(c, "Positions", field, p)]
    if field == "amount":
        return [ref(c, "Values", "pos_end", p, y) for y in YEARS if p["balance"].get(y) is None]
    if field == "interest":
        return [ref(c, "Values", "int_group", p, 2025)]
    if field in ("rate", "maturity", "early"):
        keys = ("ending_early", "sale") if field == "early" else (field,)
        result = []
        for term in keys:
            v = p["terms"].get(term) or {}
            value = v.get("value")
            if value and str(value).upper() != "NOT_FOUND":
                continue
            row = 6 + (int(p["id"][1:]) - 1) * 4 + ("rate","maturity","ending_early","sale").index(term)
            result.append(ref(c, "Terms", term, p, cell=None if c.get("legacy") else f"H{row}",
                              category="not_found" if value else "old_template" if c.get("legacy") else None))
        return result
    if field == "funding":
        if not p.get("named"):
            return position_refs(c, p, "name")
        if not p.get("is_c1"):
            return [ref(c, "Positions", "counterparty funding evidence", p, category="unresolved")]
        keys = ("cp_int_income", "cp_int_expense", "cp_pbt", "cp_particip", "cp_tax")
        missing = [k for k in keys if not any(v["var"] == k and v.get("item") == "C1"
                   and isinstance(v.get("value"), (float, int)) for v in c["values"])]
        return [ref(c, "Values", k, p, 2025) for k in missing] or [
            ref(c, "Entities", "C1 own accounts and tax base", p, category="unresolved")]
    if field == "stake":
        return [ref(c, "Values", "stake", year=2025)]
    if field == "purpose":
        return [ref(c, "Entities", "purpose", year=2025, cell="B19")]
    if field == "deduction":
        annual = c["annual"][2025]
        pairs = (("curTax", "cur_tax"), ("netInt", "int_expense_total"), ("netInt", "int_income_total"))
        refs = [ref(c, "Values", key, year=2025) for metric,key in pairs if annual.get(metric) is None and
                not any(v["var"] == key and v.get("year") == 2025 and v.get("value") is not None for v in c["values"])]
        refs.extend(ref(c, "Lending committee", key, year=2025) for key in ("tau_I","limit_ratio","limit_threshold")
                    if c["shared"].get(key) is None)
        if annual.get("EBITDA") is None:
            refs.append(ref(c, "Values", "ebitda", year=2025))
        return refs
    raise KeyError(field)


def empty_register_ref(c):
    # The company page uses the same six direction cells for an empty register.
    return ref(c,"Positions","direction",cell="D6:D11",category="not_entered")


def contribution_gaps(d, direction, sides, percentage=False):
    """Link each unavailable company contribution to the position inputs that prevented it."""
    companies = {c["name"]:c for c in d["companies"]}
    positions = {(c["name"],p["id"]):p for c,p,_ in d["all_positions"]}
    assumptions, refs, reasons = [], [], []
    labels = {"country":"counterparty country", "booking_entity":"booking country",
              "interest":"interest attributable to this position", "deduction":"borrower's usable tax deduction",
              "funding":"lender's applicable tax rate", "tau_B":"company tax rate",
              "country_rate":"counterparty country's statutory tax rate"}
    for side in sides:
        for record in d["zero_contributions"][direction][side]:
            c = companies[record["company"]]
            if percentage and c["tax_paid"] is None:
                continue
            actual_side = record.get("side",side)
            assumptions.append(dict(record,side=actual_side))
            if record["fields"]==["register"]:
                refs.append(empty_register_ref(c))
                reasons.append(f"{c['name']}: no loan or deposit was entered in Positions!D6:D11. "
                               "The workbook does not establish whether the company had a foreign group counterparty")
                continue
            p = positions[c["name"],record["position"]]
            missing = []
            for field in record["fields"]:
                missing.append(labels[field])
                if field=="tau_B":
                    refs.append(ref(c,"Shared inputs","tau_B",p,2025,cell="B10"))
                elif field=="country_rate":
                    refs.append(ref(c,"Shared inputs","counterparty_country_rate",p,2025))
                else:
                    refs.extend(position_refs(c,p,field))
            what = {"home":"home tax","abroad":"tax abroad","interest":"interest"}[actual_side]
            reasons.append(f"{c['name']}, {_publication_id(c,p)} ({p['id']}), {what}: " + ", ".join(missing))
    return assumptions, unique(refs), list(dict.fromkeys(reasons))


def tax_base_refs(d):
    return [ref(c,"Tax paid","tax_home",year=2025,cell=None if c.get("legacy") else "F6",
                category="old_template" if c.get("legacy") else None)
            for c in d["companies"] if c["tax_paid"] is None]


def unknown_scope(d, direction):
    refs = [empty_register_ref(c) for c in d["companies"] if not c["positions"]]
    for c, p, _ in d["all_positions"]:
        if p["direction"] == direction:
            for field in cross_border_scope_gaps(p, d["country"]):
                refs.extend(position_refs(c, p, field))
    return unique(refs)


def effect_cell(d, direction, side, percentage=False, whole=False):
    source = d["comparable_effects" if percentage else "effects"][direction]
    value = _net_for_print(source) if side == "net" else source[side]
    if percentage:
        # D-170: For percentages, use the tax base of the companies concerned
        # For loans: borrowers (companies with loan positions)
        # For deposits: depositors (companies with deposit positions)
        firms = set(d["effects"][direction]["firms"])  # Ensure it's a set
        # Calculate the sum of tax_paid for these firms
        tax_base = sum(c.get("tax_paid", 0) or 0 for c in d["companies"] if c["name"] in firms)
        if tax_base and tax_base > 0:
            # Special case for net percentage: show as range, not midpoint
            factor = 100 / tax_base
            if side == "net" and isinstance(value, (list, tuple)) and len(value) == 2:
                # For net percentages with a range, calculate both ends
                pct_low = value[0] * factor
                pct_high = value[1] * factor
                # Truncate to 1 decimal place
                pct_low_trunc = float(int(pct_low * 10)) / 10
                pct_high_trunc = float(int(pct_high * 10)) / 10
                # Format as range, but if they're equal, just show one value
                if pct_low_trunc == pct_high_trunc:
                    rendered = f"{pct_low_trunc:,.1f}%"
                else:
                    rendered = f"{pct_low_trunc:,.1f}% to {pct_high_trunc:,.1f}%"
            elif side == "net":
                # For net percentages without a range (single value)
                net_val = value
                if net_val is not None:
                    pct = net_val * factor
                    pct_truncated = float(int(pct * 10)) / 10
                    rendered = f"{pct_truncated:,.1f}%"
                    if pct > 0:
                        rendered = "+" + rendered
                else:
                    rendered = span(value, factor, 0 if whole else 1, "%", signed=True)
            else:
                rendered = span(value, factor, 0 if whole else 1, "%", signed=True)
        else:
            rendered = "not known"
    else:
        rendered = span(value, .001, signed=True)
    sides = (side,) if side!="net" or "net" in d["zero_contributions"][direction] else ("home","abroad")
    assumed,refs,items = contribution_gaps(d,direction,sides,percentage)
    if rendered=="not known":
        denominator_missing = percentage and (d["tax_paid"] is None or d["tax_paid"]<=0)
        if denominator_missing:
            refs.extend(tax_base_refs(d))
            if not refs:
                refs = [ref(c,"Tax paid","tax_home",year=2025,category="method") for c in d["companies"]]
            qualifier = "No positive tax denominator"
            reason = "This percentage requires a positive total of reported domestic current income tax for its matched companies."
        elif side=="net":
            qualifier = "No complete net amount available"
            reason = "No company supplies both a supported home tax amount and a supported tax amount abroad for this net effect."
        else:
            qualifier = None
            reason = ("No company has a supported contribution to this side of the tax calculation" +
                      (" among the companies included in the tax denominator." if percentage else "."))
        if items:
            reason += " Missing or unsuitable inputs: " + "; ".join(items) + "."
        cell = detail(rendered,reason,refs)
        cell.update(qualifier=qualifier,missing_contributions=assumed)
        return cell
    if not assumed:
        return rendered
    qualifier = "Missing contributions counted as zero"
    explanation = ("The net effect sums the companies with a supported amount on both sides." if side=="net"
                   else "The total sums the available company contributions.")
    reason = explanation + " Missing contributions counted as zero: " + "; ".join(items) + "."
    cell = detail(rendered,reason,refs,trace_only=True,trace_role="partial")
    cell.update(qualifier=qualifier,missing_contributions=assumed)
    return cell


def company_order(c):
    # List the largest contributors to the domestic tax denominator first.
    return (c["tax_paid"] is None, -(c["tax_paid"] or 0), c["name"])


def location_cell(d, direction):
    e = d["effects"][direction]
    refs = unknown_scope(d,direction)
    if e["countries"]:
        identified = set(e["countries"])
        ordered = [code(p.get("country")) for c,p,_ in sorted(entries(d,direction), key=lambda x: company_order(x[0]))
                   if code(p.get("country")) in identified and _booking(p,d["country"]) == d["country"]]
        names = ", ".join(dict.fromkeys(ordered + sorted(identified)))
        if refs:
            return detail(names, "Only identified foreign counterparties are listed. The location of other positions is unresolved.",
                          refs, trace_only=True, trace_role="partial")
        return names
    # D-157: If there are no foreign counterparties, check if there are loans whose country is not stated
    if direction == "loan":
        unknown_loans = [(c,p) for c,p,_ in entries(d,"loan") if not code(p.get("country"))
                         and _booking(p,d["country"]) == d["country"]]
        if unknown_loans and not e["countries"]:
            return "none known"
    # D-160: Use lowercase "none" instead of "None"
    return detail("None identified", "No foreign counterparty has been confirmed for a position booked in this country.", refs) if refs else "none"


def tax_table(d, loan_amounts):
    rows = []
    # D-157: Check for loans whose country is not stated
    unknown_loans = [(c,p) for c,p,_ in entries(d,"loan") if not code(p.get("country"))
                     and _booking(p,d["country"]) == d["country"]]
    has_unknown_loans = len(unknown_loans) > 0
    loan_countries = d["effects"]["loan"]["countries"]
    has_abroad_loans = len(loan_countries) > 0
    deposit_countries = d["effects"]["deposit"]["countries"]
    has_abroad_deposits = len(deposit_countries) > 0
    
    # D-172: Update section 1 labels
    for k,title,home,abroad in (("loan",LOANS, f"Tax saving in {d['name']}: the interest is deducted from taxable profit",
                                 "Tax on the interest abroad"),
                                ("deposit",DEPOSITS, f"Tax on the interest earned, in {d['name']}",
                                 "Tax saving abroad: the group counterparty deducts the same interest")):
        # D-157: If there are no loans from abroad but there are unknown loans, mark abroad as "none known"
        # D-22: For deposits, use "n.a." instead of "none"
        title_suffix = ""
        if k == "loan" and not has_abroad_loans and has_unknown_loans:
            title_suffix = "none known"
        elif k == "deposit" and not has_abroad_deposits:
            title_suffix = "n.a."
        # D-171: Check if all tax effects for this block are not known
        # This happens when interest is not reported for deposits or loans
        all_effects_unknown = False
        def is_unknown(cell):
            # effect_cell returns either a string or a dict with 'text' key
            if isinstance(cell, dict):
                return cell.get("text") == "not known"
            return cell == "not known"
        
        if k == "deposit":
            # For deposits, check if all home, abroad, and net effects are None/not known
            effects = d["effects"]["deposit"]
            if (is_unknown(effect_cell(d, "deposit", "home")) and 
                is_unknown(effect_cell(d, "deposit", "abroad")) and
                is_unknown(effect_cell(d, "deposit", "net"))):
                all_effects_unknown = True
        elif k == "loan":
            # For loans, similar check (though this case is less common)
            effects = d["effects"]["loan"]
            if (is_unknown(effect_cell(d, "loan", "home")) and 
                is_unknown(effect_cell(d, "loan", "abroad")) and
                is_unknown(effect_cell(d, "loan", "net"))):
                all_effects_unknown = True
        
        # D-170: Add base text to percentage column in heading row
        if k == "loan":
            firms = set(d["effects"]["loan"]["firms"])  # Ensure it's a set
            # For loans, include both abroad and unknown loans in the base
            if has_unknown_loans:
                unknown_firms = set(c["name"] for c,p in unknown_loans)
                firms = firms | unknown_firms
        else:
            firms = set(d["effects"]["deposit"]["firms"])  # Ensure it's a set
        # D-171: For blocks with all unknown effects, use empty base
        if all_effects_unknown:
            base = ""
        else:
            base = base_text(firms)
        
        rows.extend([[title, title_suffix, base]])
        # D-157: If there are loans whose country is not stated, add a block for them
        # D-165: Block heading without company count
        if k == "loan" and has_unknown_loans:
            num_companies = len(set(c["name"] for c,p in unknown_loans))
            label = "Loans from group counterparties, country not stated"
            rows.append([label, "", ""])
            # For loans with unknown country, tax reduced at home is counted in full
            # Tax collected by the group counterparty is "not known"
            # Sum up home_tax_reduction for all unknown loans
            total_home_tax = sum(p.get("home_tax_reduction", 0) or 0 for c,p in unknown_loans)
            if total_home_tax != 0 and d.get("tax_paid") and d["tax_paid"] > 0:
                # Amount in million, negative (reduction)
                amount_val = -total_home_tax / 1000
                # Percentage
                pct_val = -total_home_tax / d["tax_paid"] * 100
                rows.append([home, span(amount_val, 1, 1, "", signed=True), span(pct_val, 1, 1, "%", signed=True)])
            else:
                rows.append([home, "not available", ""])
            # D-171: No row for the lender's tax in country-not-stated block
            # rows.append(["Tax collected by the group counterparty", "not known", ""])
        # D-171: If all effects are unknown, add a single row for the block
        # But skip for loans when there are unknown loans (handled by country-not-stated block)
        if all_effects_unknown and not (k == "loan" and has_unknown_loans):
            # Determine the reason - look at the first missing contribution
            reason = "the interest is not reported"
            if k == "deposit":
                # Check the zero_contributions to find the reason
                for record in d["zero_contributions"]["deposit"].get("home", []):
                    if "interest" in record.get("fields", []):
                        reason = "the interest is not reported"
                        break
            rows.append([f"Tax change in {d['name']} and abroad", "not known", reason])
        else:
            # D-160: Only add COUNTERPARTIES row if there are countries to display
            # Skip for loans when title_suffix is "none known" (no abroad loans, only unknown)
            # D-22: For deposits, also skip COUNTERPARTIES row when there are no deposits abroad (title_suffix is "n.a.")
            if (k == "loan" and title_suffix != "none known") or (k == "deposit" and title_suffix not in ("none", "n.a.")):
                rows.append([COUNTERPARTIES, location_cell(d,k), ""])
            # D-169: Update net label
            # Skip tax effect rows for loans when title_suffix is "none known" (handled by country-not-stated block)
            for side, label in (("home",home), ("abroad",abroad), ("net","Net change in tax collected, all countries")):
                amount = loan_amounts[side] if k == "loan" and side in loan_amounts else effect_cell(d,k,side)
                if not (k == "loan" and title_suffix == "none known"):
                    rows.append([label, amount, effect_cell(d,k,side,True)])
    return table("", ["", d["currency"] + " million", TAX_PERCENT_LABEL], rows)

# 2. Use the same disclosure populations and financial units for country and
# overview. The loan-purpose row counts only positions whose balances rose.
INPUTS = [
    ("Amounts and interest", None, None),
    ("Amount owed, each year", "amount", "1, 2"),
    ("Interest for the year", "interest", "1"),
    # D-172: changed label
    ("Deducting the interest saves tax (tax paid; interest below the legal cap)", "deduction", "1"),
    ("Group counterparty", None, None), ("Group counterparty named", "name", "1"),
    ("Its country", "country", "1"), ("Group counterparty's funding and tax (loans from abroad or from a country not stated)", "funding", "1"),
    ("Terms", None, None), ("Interest rate, or how it is set", "rate", "—"),
    # D-173: changed from "Ending" to "Repaying"
    ("Maturity", "maturity", "—"), ("Whether it can be repaid early; what happens if the company is sold", "early", "—"),
    ("Ownership and purpose", None, None), ("Parent's stake in the company", "stake", "1"),
    ("Purpose of new group loans", "purpose", "2")]
DEPOSIT_INPUTS = [
    ("Amounts and interest", None, None), ("Amount, each year", "amount", "2"),
    ("Interest earned for the year", "interest", "1"), ("Group counterparty", None, None),
    # D-173: changed from "Ending" to "Repaying"
    ("Group counterparty and its country", "identity", "1"), ("Terms", None, None),
    ("Interest rate, or how it is set", "rate", "—"), ("Notice for withdrawing", "maturity", "—"),
    ("Whether it can be repaid early; what happens if the company is sold", "early", "—")]


def entries(d, direction):
    return [(c,p,f) for c,p,f in d["all_positions"] if p["direction"]==direction]


def tested_entries(d, direction):
    """Return only tested positions (C1 loans) for D-152."""
    if direction == "loan":
        return [(c,p,f) for c,p,f in d["all_positions"] if p["direction"]==direction and p.get("is_c1")]
    return entries(d, direction)


def assessment(c,p,f,key):
    if key == "identity":
        keys = [k for k in ("name","country") if f[k] != "stated"]
        if not keys:
            return "stated", []
        return "partly" if len(keys) == 1 else "missing", [r for k in keys for r in position_refs(c,p,k)]
    # The worked disclosure row asks whether either termination or a sale
    # condition is stated. The country model tests both contract fields.
    status = f.get(key)
    return status, position_refs(c,p,key) if status and status != "stated" else []


def coverage_cell(d, direction, key):
    counts, exceptions, refs = Counter(), [], []
    # D-163: For "funding" key on loans, only count loans from abroad or from a country not stated
    if direction == "loan" and key == "funding":
        home = d["country"]
        positions = [(c,p,f) for c,p,f in d["all_positions"] if p["direction"]==direction 
                     and (code(p.get("country")) != home or not code(p.get("country")))]
    # D-181: Count all group loans existing at end of 2025 (not just C1)
    elif direction == "loan":
        positions = entries(d, direction)
    else:
        positions = entries(d, direction)
    for c,p,f in positions:
        status, causes = assessment(c,p,f,key)
        if status is None:
            continue
        counts[status] += 1
        # D-171: For funding row, don't list exceptions for positions where name is not stated
        # (they're already listed in the "Group counterparty named" row)
        if status != "stated" and not (key == "funding" and f.get("name") != "stated"):
            exceptions.append(f"{c['name']}, {_publication_id(c,p)}: {'not entered' if status == 'missing' else status}")
            refs.extend(causes)
    description = "; ".join(exceptions)
    exceptions_cell = detail(description, "These entries were partly disclosed, estimated or unresolved.", refs, trace_only=True, trace_role="disclosure") if exceptions else "—"
    count = re.sub(r"(\d+) partly", r"+\1 partly", disclosure_text(counts))
    return count, exceptions_cell


def disclosure_table(d, direction):
    label = "Group loans" if direction=="loan" else "Deposits with group counterparties"
    rows = []
    for name,key,used in INPUTS if direction=="loan" else DEPOSIT_INPUTS:
        if key is None:
            rows.append([name,"","","",""])
        else:
            count, exceptions = coverage_cell(d,direction,key)
            whose = "the group counterparty's" if key=="funding" else "the company's"
            rows.append([name,used,whose,count,exceptions])
    return table(label, ["Input","Used in section","In whose reports","Found for","Where not found"], rows)


def group_name(c):
    # A direct parent may be the deposit counterparty while its US parent issues
    # the group report. Use the uniquely registered group-report issuer if known.
    issuers = {s["issuer"] for s in c["sources"] if s.get("type") == "GRP" and s.get("issuer")}
    return next(iter(issuers)) if len(issuers)==1 else c.get("parent") or "group not entered"


def access_table(d):
    previous = d["document"]["sections"][2]["tables"][2]["rows"]
    companies = {c["name"]:c for c in d["companies"]}
    rows, notes, refs = [], [], []
    for _, firm, requirement, published, access in sorted(previous, key=lambda row: company_order(companies[row[1]])):
        c = companies[firm]
        # The committee log records publisher/venue together in one free-text
        # field. Preserve it as supplied rather than inferring a publisher.
        source = [ref(c,"CbCR access","publisher and location",year=2025)]
        if published == "Unrecorded":
            publisher = detail("not entered", "No publisher was recorded.",source)
            where = detail("not entered","No publication location was recorded.",source)
        else:
            publisher_match = re.search(r"(?:^|[;|])\s*publisher\s*[:=]\s*([^;|]+)",published,re.I)
            location_match = re.search(r"(?:^|[;|])\s*(?:where|venue|location)\s*[:=]\s*([^;|]+)",published,re.I)
            publisher = publisher_match.group(1).strip() if publisher_match else "See the combined publication entry"
            where = location_match.group(1).strip() if location_match else published
        reachable = access if access != "No attempt recorded" else detail("not entered","No access attempt is recorded for this company.",
                         [ref(c,"CbCR access","access attempts",year=2025)])
        rows.append([f"{group_name(c)} ({firm})",publisher,where,reachable])
        if requirement == "Unrecorded":
            refs.append(ref(c,"Ownership committee","required publication venue",year=2025))
        notes.append(f"{firm}: {'not entered' if requirement == 'Unrecorded' else requirement}.")
    out = table("Public country-by-country reports of the groups",["Group (company assessed)","Published by","Where","Reachable"],rows)
    return out, "Required publication venues as recorded by the ownership committee. " + " ".join(notes), refs


def size_gaps(d):
    # Section 2 prints loan balances/EBITDA in both years, the change in loans
    # and the deposit ratio in 2025. Keep the actual fields the calculator used.
    firms = {c["name"]:c for c in d["companies"]}
    refs, by_year = [], {}
    for item in d["size_zero_contributions"]:
        direction,year,field = item["direction"],item["year"],item["field"]
        if direction=="deposit" and year!=2025:
            continue
        c = firms[item["company"]]
        p = next((p for p in c["positions"] if p["id"]==item.get("position")),None)
        if field in ("S","C"):
            cell = chr(ord("C")+year-2021) + ("12" if field=="S" else "13")
            refs.append(ref(c,"Parameters",field,year=year,cell=cell))
        else:
            refs.append(ref(c,"Values",field,p,year))
        if field=="ebitda":
            for component in ("ebit","da"):
                if not any(r["var"]==component and r.get("year")==year and r.get("value") is not None
                           for r in c["values"]):
                    refs.append(ref(c,"Values",component,year=year))
        label = "closing balance" if field in ("pos_end","S","C") else field.upper()
        source = c["name"] + (f", {_publication_id(c,p)} ({p['id']})" if p else "")
        by_year.setdefault((direction,year),[]).append(f"{source}, {label}")
    notes = []
    for (direction,year),items in by_year.items():
        size = d["sizes"][direction][year]
        totals = []
        for field,label in (("balance","balances"),("ebitda","EBITDA")):
            amount = size[field]
            totals.append(f"the sum of available company {label} is {amount/1000:,.3f} million {d['currency']}"
                          if amount is not None else f"no company amount is available for {label}")
        notes.append(f"{year} {direction} ratio: " + "; ".join(totals) + ". Missing or unsuitable inputs: " +
                     "; ".join(items) + ".")
    return unique(refs), notes


LOAN_RANGE_SENTENCE = ("Where the lender's tax is known only as a range, the hatched band shows the range of the "
                       "break-even stake.")


def _bounds(value):
    """A number or a (low, high) pair as (low, high); None if unknown."""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        if value[0] is None or value[1] is None:
            return None
        return (min(value), max(value))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return (value, value)
    return None


def _per_100(rate):
    """A tax rate as tax on 100 of interest: 6, 25.8."""
    x = round(rate * 100, 1)
    return str(int(x)) if x == int(x) else f"{x:.1f}"


def _loan_chart_section(d):
    """D-176: Build the 'The break-even stake' section with the per-loan chart."""
    # Fixed paragraph from the spec
    LOAN_PARAGRAPH = (
        "A company that borrows from its group saves tax at home; the group gets only its own share of that saving, while "
        "the tax on the interest falls on the group alone. The loan lowers the group's tax only if the group owns more than "
        "the break-even stake: the tax on the interest divided by the tax saving at home. How much tax a group lender pays "
        "on the interest depends on the tax rules of its country and on how it is financed: a lender funded with its own "
        "capital is taxed on all the interest; one funded with borrowed money pays tax only on its margin, the difference "
        "between the interest it earns and the interest it pays. Shown for each company's largest group loan from abroad "
        "(or its largest group loan where none is from abroad) where the test gives a result. The shaded part shows the "
        "stakes at which the group gains; the black line is the group's stake.")
    
    # Get all C1 positions with known results
    # D-176: only loans tested whose result is known (outcome is "above", "below", or "equal")
    rows = []
    for c in d["companies"]:
        for p in c["positions"]:
            if p.get("is_c1") and p["direction"] == "loan":
                outcome = p.get("outcome")
                break_even_val = p.get("break_even")
                # Only include loans with known results
                if outcome in ("above", "below", "equal") and break_even_val is not None:
                    lender_tax = p.get("lender_tax")
                    if lender_tax is None:
                        continue
                    
                    lender_bounds = _bounds(lender_tax)
                    be_bounds = _bounds(break_even_val)
                    if lender_bounds is None or be_bounds is None:
                        continue

                    # Sublabel: the lender's tax on 100 of interest, or its range
                    lender_name = p.get("name") or "a lender not named"
                    country_code = code(p.get("country"))
                    country_name = COUNTRIES.get(country_code, p.get("country", "country not stated")) or "country not stated"
                    if country_name == "Netherlands":
                        country_name = "the Netherlands"
                    elif country_name == "United States":
                        country_name = "the United States"
                    if lender_bounds[0] == lender_bounds[1]:
                        pays = _per_100(lender_bounds[0])
                    else:
                        pays = f"between {_per_100(lender_bounds[0])} and {_per_100(lender_bounds[1])}"
                    sublabel = f"loan from {lender_name} ({country_name}); the lender pays {pays} on 100 of interest"

                    # Stake: the group's stake in the borrowing company
                    stake = c.get("stake", 1.0)
                    stake_pct = round(stake * 100)
                    effect = "lowers" if outcome == "above" else "raises"

                    # D-176: result wording; a range is drawn as a hatched band {low, high}
                    if be_bounds[0] == be_bounds[1]:
                        be_draw = be_bounds[0]
                        if be_draw >= 1:
                            result = "no stake is enough: the loan raises the group's tax"
                        else:
                            result = (f"gains above {round(be_draw * 100)}%: the group owns {stake_pct}%, "
                                      f"so the loan {effect} the group's tax")
                    else:
                        be_draw = {"low": be_bounds[0], "high": be_bounds[1]}
                        result = (f"break-even between {round(be_bounds[0] * 100)}% and {round(be_bounds[1] * 100)}%: "
                                  f"the group owns {stake_pct}%, so the loan {effect} the group's tax")

                    rows.append({
                        "label": c["name"],
                        "sublabel": sublabel,
                        "break_even": be_draw,
                        "stake": stake,
                        "result": result
                    })

    if not rows:
        return None
    
    # Sort rows by break_even value (ascending) to match expected order
    rows.sort(key=lambda r: r["break_even"]["low"] if isinstance(r["break_even"], dict) else r["break_even"])
    
    # Build text version
    text_parts = [f"{row['label']}: {row['result']}" for row in rows]
    chart_text = "; ".join(text_parts)
    
    # Build chart block
    chart_block = {
        "type": "chart",
        "chart": {
            "kind": "break_even_loans",
            "rows": rows
        },
        "text": chart_text
    }
    
    # D-178: Add HTML for the chart
    build_html(chart_block)
    
    paragraph = LOAN_PARAGRAPH
    if any(isinstance(r["break_even"], dict) for r in rows):
        paragraph += " " + LOAN_RANGE_SENTENCE
    return section("The break-even stake", [block("paragraph", paragraph), chart_block])


def _english_country(cp):
    name = COUNTRIES.get(cp, cp)
    return {"Netherlands": "the Netherlands", "United States": "the United States"}.get(name, name)


def _ladder_section(countries, overview_doc):
    """D-177: the '3 Tax: how much of the borrowing company must the group own?' section with the rate ladder.

    Per panel (home country): t = 100 x tau_I of the borrowing companies (their mean, with "about", where they
    differ); rows x = 5, 10, ..., 30 with b = x / t; the countries of the group counterparties abroad (loans and
    deposits) of the panel's companies, placed by their statutory rate from Shared inputs."""
    rows_x = [5, 10, 15, 20, 25, 30]
    panels, takeaway_parts = [], ["Take-aways."]
    for d in countries:
        companies_with_loans = [c for c in d["companies"] if any(p["direction"] == "loan" for p in c["positions"])]
        if not companies_with_loans:
            continue
        rates = [c.get("shared", {}).get("tau_I") for c in companies_with_loans]
        rates = [r for r in rates if isinstance(r, (int, float)) and not isinstance(r, bool) and r > 0]
        if not rates:
            continue
        tau = sum(rates) / len(rates)
        about = max(rates) - min(rates) > 1e-9
        t = tau * 100
        t_text = ("about " if about else "") + _per_100(tau)

        companies_list = sorted(({"name": c["name"], "stake": c["stake"]} for c in companies_with_loans
                                 if isinstance(c.get("stake"), (int, float))), key=lambda x: x["stake"], reverse=True)

        # Counterparties abroad whose country is known, with their statutory rate (Shared inputs)
        statutory, lenders = {}, set()
        for c in d["companies"]:
            for p in c["positions"]:
                cp = code(p.get("country"))
                if not cp or cp == d["country"]:
                    continue
                rate = c.get("country_rates", {}).get(cp)
                if isinstance(rate, (int, float)) and not isinstance(rate, bool) and cp not in statutory:
                    statutory[cp] = rate * 100
                if p["direction"] == "loan" and c in companies_with_loans:
                    lenders.add(cp)
        placed = {x: [] for x in rows_x}
        for cp, rate in statutory.items():
            nearest = min(rows_x, key=lambda x: (abs(rate - x), x))
            if abs(rate - nearest) <= 2.5 + 1e-9:
                placed[nearest].append({"name": _english_country(cp), "approx": abs(rate - nearest) >= 0.5 - 1e-9,
                                        "bold": cp in lenders})

        rows = []
        for x in rows_x:
            break_even = round(x / t, 4)
            if break_even < 1:
                result = f"gains above {round(break_even * 100)}%"
            else:
                result = f"no stake is enough ({round(break_even * 100)}%)"
            rows.append({
                "tax": x,
                "label": f"Lender's tax: {x} on 100 of interest",
                "break_even": break_even,
                "result": result,
                "reference": "rate of the global minimum tax" if x == 15 else None,
                "countries": sorted(placed[x], key=lambda c: c["name"].replace("the ", "", 1)),
            })
        panels.append({
            "country": d["name"],
            "saving": f"the borrowing company saves {t_text} per 100 of interest",
            "companies": companies_list,
            "rows": rows,
        })

        # Take-aways (D-177): companies in descending order of stake; the first "less than about", then "about"
        described = []
        for i, c in enumerate(companies_list):
            v = round(c["stake"] * t)
            described.append(f"at {c['name']} ({round(c['stake'] * 100)}%) {'less than about' if i == 0 else 'about'} {v}")
        takeaway_parts.append(f"In {d['name']}, a group loan lowers the group's tax only if the lender pays less tax on "
                              f"100 of interest than the group's stake times {t_text}: " + ", ".join(described) + ".")
        takeaway_parts.append(f"At {t_text} or more, it raises the group's tax at any stake.")

    if not panels:
        return None

    chart_dict = {"kind": "break_even_ladder", "panels": panels}
    text_parts = []
    for panel in panels:
        row_texts = [f"{row['label']}: {row['result']}" for row in panel["rows"]]
        text_parts.append(f"{panel['country']}: " + "; ".join(row_texts))
    chart_text = "; ".join(text_parts)

    takeaways_paragraph = " ".join(takeaway_parts)
    
    chart_block = {
        "type": "chart",
        "chart": chart_dict,
        "text": chart_text
    }
    
    # D-178: Add HTML for the chart
    build_html(chart_block)
    
    return section(LADDER_HEADING, [
        block("paragraph", LADDER_P1),
        block("paragraph", LADDER_P2),
        chart_block,
        block("paragraph", takeaways_paragraph),
        block("note", LADDER_NOTE)
    ])


# ---------------------------------------------------------------- D-185: the note under section 1, fixed wording

_ARTICLE = {"Netherlands": "the Netherlands", "United States": "the United States"}


def _country_name(cp):
    name = COUNTRIES.get(cp, cp)
    return _ARTICLE.get(name, name)


def _amount(value, currency):
    shown = span(value, .001)
    return "not known" if shown == "not known" else f"{currency} {shown} million"


def _block_known(e):
    def any_known(v):
        if v is None:
            return False
        if isinstance(v, list):
            return any(x is not None for x in v)
        return True
    return any_known(e.get("home")) or any_known(e.get("abroad"))


def _gap_word(status):
    return {"not found": "not found", "missing": "not entered"}.get(status, "not known")


def _lender_basis(c, p):
    from country import lender_funding
    basis = lender_funding(c, p) or ""
    low = basis.lower()
    mix = re.match(r"(\d+%) own capital and (\d+%) borrowed money", basis)
    if mix:
        return f"from its accounts: {mix.group(1)} own capital, {mix.group(2)} borrowed money"
    if low.startswith("funded with own capital"):
        return "from its accounts: funded with its own capital"
    if low.startswith("funded with borrowed money"):
        return "from its accounts: funded with borrowed money"
    if "combine lines" in low:
        return "its accounts show the interest only with other income"
    if "statutory rate" in low or "assumed" in low:
        return "its accounts are not published"
    return ""


def _interest_basis(p):
    basis = str(p.get("interest_basis") or "")
    if basis.startswith("estimated: fixed rate"):
        return "interest estimated from the stated rate and the average balance"
    if basis.startswith("estimated: remainder of reported joint"):
        return "interest estimated as the reported joint interest less that of the other positions"
    if basis.startswith("estimated"):
        return "interest estimated"
    return ""


def _section1_note(d, tax_notes):
    """The note under the section 1 table, in the order and wording of D-185."""
    from company import bounds as _bounds_of
    home, currency, name = d["country"], d["currency"], d["name"]
    lines = []
    keep = lambda prefix: [t for t in tax_notes if t.startswith(prefix)]
    # 1, 2: one line per block with positions abroad; a block whose tax change is not known keeps its D-171 line
    for direction, title, where in (("loan", "Loans from group counterparties abroad", "lenders in"),
                                    ("deposit", "Deposits with group counterparties abroad", "in")):
        e = d["effects"][direction]
        if not e["firms"]:
            continue
        special = [] if _block_known(e) else keep("the loan from abroad" if direction == "loan" else "the deposit abroad")
        if not special:
            n = len(e["firms"])
            countries = ", ".join(_country_name(x) for x in sorted(e["countries"], key=_country_name)) or "not stated"
            lines.append(f"{title}: {n} {'company' if n == 1 else 'companies'}; {where} {countries}; "
                         f"interest for 2025 {_amount(e['interest'], currency)}.")
        else:
            lines.extend(t[:1].upper() + t[1:] for t in special)   # D-189: a sentence starts with a capital
    # 3: lender's country not stated
    unknown_loans = [(c, p) for c, p, _ in entries(d, "loan") if not code(p.get("country"))
                     and _booking(p, home) == home]
    for t in keep("Loans from group counterparties, country not stated"):
        if unknown_loans and all(c["currency"] == currency and interval(p.get("home_tax_reduction")) is not None
                                 for c, p in unknown_loans):
            maximum = sum(interval(p["home_tax_reduction"])[1] for c, p in unknown_loans)
            t += f" If all of this interest was paid abroad, the tax saving at home would be at most {_amount(maximum, currency)}."
        lines.append(t)
    # 4: domestic loans (D-182)
    lines.extend(keep("Loans from group counterparties in "))
    # 5: the base of the percentages, only for blocks whose tax change is computed (D-170, D-171)
    tax = {c["name"]: c.get("tax_paid") for c in d["companies"]}
    parts = []
    for direction in ("loan", "deposit"):
        e = d["effects"][direction]
        firms = sorted(e["firms"])
        if not firms or not _block_known(e):
            continue
        known = [tax[f] for f in firms if tax.get(f) is not None]
        amount = f"{currency} {sum(known) / 1000:,.0f} million" if len(known) == len(firms) else "not known"
        who = firms[0] if len(firms) == 1 else ("the three companies" if len(firms) == 3 else f"the {len(firms)} companies")
        part = f"{who} {amount}"
        if part not in parts:
            parts.append(part)
    if parts:
        lines.append("Percentages: of the corporate income tax paid for 2025 by the companies concerned, including "
                     "subsidiaries taxed with them: " + "; ".join(parts) + ".")
    if d.get("tax_excluded"):
        lines.append("The corporate income tax paid is not known for " + ", ".join(d["tax_excluded"]) +
                     "; its positions are in the amounts, not in the percentages.")
    # 6, 7: per position abroad booked at home
    for c, p, _ in d["all_positions"]:
        cp = code(p.get("country"))
        if _booking(p, home) != home or cp in (home, "", None):
            continue
        label = f"{c['name']}, {_publication_id(c, p)} ({_country_name(cp)})"
        if p["direction"] == "loan":
            lt = _bounds_of(p.get("lender_tax"))
            if lt is None:
                continue
            pays = _per_100(lt[0]) if lt[0] == lt[1] else f"between {_per_100(lt[0])} and {_per_100(lt[1])}"
            extra = [x for x in (_lender_basis(c, p), _interest_basis(p)) if x]
            lines.append(f"{label}: the lender pays {pays} on 100 of interest" + "".join("; " + x for x in extra) + ".")
        else:
            rate = p.get("country_rate")
            if rate is None:
                continue
            lines.append(f"{label}: the group company is assumed to deduct the interest at the statutory rate of "
                         f"{span(rate, 100, 1, '%')}.")
    # 8: what is not in the totals, with gap words
    statuses = {(c["name"], p["id"]): f for c, p, f in d["all_positions"]}
    nouns = {"country": "the counterparty's country", "booking_entity": "the booking country", "interest": "interest",
             "deduction": "the tax deduction", "funding": "the lender's tax", "tau_B": "the company's tax rate",
             "country_rate": "the statutory tax rate of the counterparty's country"}
    gaps = []
    positions = {(c["name"], p["id"]): (c, p) for c, p, _ in d["all_positions"]}
    for direction in ("loan", "deposit"):
        for record in d["zero_contributions"][direction]["interest"]:
            if record.get("fields") == ["register"]:
                gaps.append(f"{record['company']}: positions not entered")
                continue
            c, p = positions[record["company"], record["position"]]
            st = statuses.get((c["name"], p["id"]), {})
            # Template v0.62: an empty country cell means the report does not state the country (D-157)
            what = ", ".join(f"{nouns.get(fl, fl)} " + ("not stated" if fl == "country" else _gap_word(st.get(fl)))
                             for fl in record["fields"])
            gaps.append(f"{c['name']}, {_publication_id(c, p)}: {what}")
    gaps = list(dict.fromkeys(gaps))
    if gaps:
        lines.append("Not in the totals: " + "; ".join(gaps) + ".")
    # 9: fixed close
    lines.append("Amounts are rounded; the net is the sum of the rounded amounts. Not included: withholding tax on interest "
                 "paid abroad, and restrictions on deducting interest on group debt. The group gets only its share of the tax "
                 "saving, but bears all the tax on the interest.")
    return " ".join(lines)


def country_page(d):
    name, companies = d["name"], d["companies"]
    tax_notes = d["document"]["sections"][0]["paragraphs"]
    # D-176: Filter out break-even stake test sentences from notes
    tax_notes = [n for n in tax_notes if "The break-even stake test covers" not in n]
    size_notes = list(d["document"]["sections"][1]["paragraphs"])
    size_causes, size_details = size_gaps(d)
    scope_causes = []
    for direction in ("loan","deposit"):
        _, refs, _items = contribution_gaps(d,direction,("interest",))
        scope_causes.extend(refs)
    scope_causes.extend(tax_base_refs(d))
    take = next((p for p in tax_notes if p.startswith("By amount owed")), "")
    table_note = _section1_note(d, tax_notes)
    # Use the same amount cells for the cards and the published tax table.
    # A missing input on one side of the loan does not suppress the other side.
    loan_amounts = {side: effect_cell(d, "loan", side) for side in ("home", "abroad")}
    excluded_shares = d.get("share_excluded",[])
    share_refs = [r for r in size_causes if r["company"] in excluded_shares and r.get("year")==2025 and
                  (r["field"]=="S" or r["field"]=="pos_end" and
                   any(c["name"]==r["company"] and p["id"]==r.get("position") for c,p,_ in entries(d,"loan")))]
    # D-176: Remove break-even stake test sentences from take-aways
    takeaway_sentence = d.get("takeaway_sentence", "")
    # Filter out break-even stake test sentences
    if "The break-even stake test covers" in takeaway_sentence:
        takeaway_sentence = ""
    
    # D-185: no take-aways sentence without a result to report
    takeaway_text = takeaway_sentence or take
    takeaway = block("paragraph", "Take-aways. " + takeaway_text, share_refs) if takeaway_text else None
    if share_refs:
        takeaway.update(output="Break-even shares by year-end loan balance",
                        reason="The distribution uses companies with complete year-end group loan balances. Missing balances: "
                        +", ".join(excluded_shares)+".")
    sec1 = section("1 Corporate income tax, 2025", [
        block("table",tax_table(d, loan_amounts)), block("note",table_note,scope_causes)] + ([takeaway] if takeaway else []))
    
    # D-176: Add "The break-even stake" section with chart
    loan_chart_section = _loan_chart_section(d)
    
    size_block = block("paragraph"," ".join(size_notes),size_causes)
    if size_details:
        size_block.update(reason=" ".join(size_details),
                          output="Size of the group loans and deposits")
    sec2 = section("2 Size of the group loans and deposits",[size_block])
    access,access_note,access_refs = access_table(d)
    disclosure_scope = d["document"]["sections"][2]["paragraphs"][0]
    sec3 = section("3 Sources and transparency",[
        block("paragraph",disclosure_scope + " Each company, counterparty and direction counts once. "
              "The purpose row covers loans whose balances rose from 2024 to 2025."),
        block("table",disclosure_table(d,"loan")),
        block("note","A partial entry means the report gives only part of the information requested."),
        block("table",disclosure_table(d,"deposit")),block("table",access),
        block("note",access_note+" The public country-by-country reports’ figures do not enter these tax estimates.",access_refs),
        block("note",GLOSSARY)])
    company_names = ", ".join(c["name"] for c in companies)
    # D-172: Add opening sentence and does not judge
    intro = [OPENING_SENTENCE, ""] + [NOT_JUDGE_SENTENCE, ""] + [f"The assessment covers {company_names} in {name}. "
             "It includes listed non-financial companies controlled by multinational groups. "
             "Section 1 covers group counterparties abroad. The company reports give the individual positions and sources."]
    # D-176: Insert loan chart section after sec1 if it exists
    sections = [sec1]
    if loan_chart_section:
        sections.append(loan_chart_section)
    sections.extend([sec2, sec3])
    
    page = document("country", f"{name}, 2025: tax consequences of intra-group loans and deposits of listed companies",
                    intro, sections)
    metrics = []
    for side, label, subtitle in (("home", "Tax saving at home", "Cross-border group loans"),
                                  ("abroad", "Tax on the interest abroad", "On the same interest")):
        # The table expresses changes in national receipts. The first card
        # expresses the same reduction as a positive saving, in millions.
        factor = -1 if side == "home" else 1
        amount = scaled(d["effects"]["loan"][side], factor)
        # D-160: "none known" without group loans from abroad (as in section 1); "not known" where an input is missing
        no_loans = not d["effects"]["loan"]["firms"]
        if amount is None:
            value = "none known" if no_loans else "not known"
        else:
            value = f"{d['currency']} {format_amount(amount, 1, .001, True)}m"
        metric = dict(label=label, value=value, detail=subtitle)
        cell = loan_amounts[side]
        if isinstance(cell, dict) and not no_loans:
            metric["trace"] = cell
        metrics.append(metric)
    metrics.append(dict(label="Companies assessed", value=str(len(companies)), detail=name))
    page["metrics"] = metrics
    return page

# 3. Overview reference values originate in the committee and country calculations.
# Switch their orientation to one column per country without aggregating currencies.
# D-179: overview page 1 in fixed form, over all loans and deposits existing at the end of 2025.
OVERVIEW_ABOUT = ("About this overview. It summarizes the country pages. Assessed were {companies}, each controlled by a "
                  "parent company heading a multinational group; each company was invited to comment before "
                  "publication. A group loan is money a company owes to another company of its group; a deposit is "
                  "cash it places with one, e.g. in a cash pool. The group counterparty is the company of the same "
                  "group on the other side. We analysed {loans} and {deposits} existing at the end of 2025; several "
                  "loans with the same group counterparty count as one. In brackets: the number of loans or deposits "
                  "behind a figure.")
FINDING_TEXTS = (
    ("early", "all", "loans and deposits: the reports state whether it can be repaid early or what happens to it if the company is sold ({n})."),
    ("funding", "funding", "loans from abroad or from a country not stated: the reports found state how the lender is funded, which affects the tax it pays on the interest ({n})."),
    ("interest", "all", "loans and deposits: the interest for the year is reported for the position itself ({n})."))
WHO_ROWS = (("named", "name", "all"), ("its country stated", "country", "all"),
            ("its funding and tax published (loans from abroad or from a country not stated)", "funding", "funding"))
GAP_ROWS = (("early", "Whether the position can be repaid early, or what happens to it if the company is sold"),
            ("interest", "The interest for the year on the position itself"),
            ("rate", "The interest rate, or how it is set"),
            ("maturity", "Maturity, or notice for withdrawing"))
GAPS_INTRO = "The items not stated most often, loans and deposits together, ranked by how often they occur:"
SOURCES_NOTE = ("Reports searched: annual reports, single-entity accounts and announcements of the companies, and the "
                "published accounts of the group counterparties. Counted over loans and deposits existing at the end "
                "of 2025.")


def _funding_positions(d):
    home = d["country"]
    return [(c,p,f) for c,p,f in entries(d,"loan") if not code(p.get("country")) or code(p.get("country")) != home]


def _stated_count(positions, key):
    """How many positions state `key` in full (stated in part counts as not stated)."""
    field = "name" if key == "name" else key
    n = 0
    for c,p,f in positions:
        status = f.get(field) if key in ("name","country") else assessment(c,p,f,key)[0]
        n += status == "stated"
    return n


def _scope(d, which):
    return entries(d,"loan") + entries(d,"deposit") if which == "all" else _funding_positions(d)


def _count_cells(countries, key, which, together_suffix=True):
    per = [(_stated_count(_scope(d,which),key), len(_scope(d,which))) for d in countries]
    k, n = sum(a for a,_ in per), sum(b for _,b in per)
    if len(countries) == 1:
        return [f"{k} of {n} ({n})"], k, n
    return [f"{a} of {b}" for a,b in per] + [f"{k} of {n} ({n})"], k, n


def _overview_page1(countries):
    names = [d["name"] for d in countries]
    def listing(xs):
        return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
    per_country = [f"{len(d['companies'])} listed {'company' if len(d['companies'])==1 else 'companies'} in {d['name']}"
                   if i == 0 else f"{len(d['companies'])} in {d['name']}" for i,d in enumerate(countries)]
    loans = sum(len(entries(d,"loan")) for d in countries)
    deposits = sum(len(entries(d,"deposit")) for d in countries)
    about = OVERVIEW_ABOUT.format(companies=listing(per_country), loans=plural(loans,"group loan"),
                                  deposits=plural(deposits,"deposit"))
    findings = []
    for key, which, text in FINDING_TEXTS:
        _, k, n = _count_cells(countries, key, which)
        findings.append({"type":"finding", "figure":f"{k} of {n}", "text":text.format(n=n)})
    key_findings = section("Key findings", findings)
    heads = ["The group counterparty"] + (names + ["Together"] if len(countries) > 1 else names)
    who_rows = [[label] + _count_cells(countries, key, which)[0] for label, key, which in WHO_ROWS]
    who = section("1 Who is on the other side?", [block("table", table("", heads, who_rows))])
    ranked = []
    for order, (key, label) in enumerate(GAP_ROWS):
        per = [(len(_scope(d,"all")) - _stated_count(_scope(d,"all"),key), len(_scope(d,"all"))) for d in countries]
        k, n = sum(a for a,_ in per), sum(b for _,b in per)
        ranked.append((-k, order, label, per, k, n))
    ranked.sort()
    gap_rows = []
    for rank, (_, _, label, per, k, n) in enumerate(ranked, 1):
        cells = [f"{k} of {n} ({n})"] + ([f"{a} of {b}" for a,b in per] if len(countries) > 1 else [])
        gap_rows.append([f"{rank}. {label}"] + cells)
    gap_heads = ["", "Not stated for"] + (names if len(countries) > 1 else [])
    rose = [(c,p,f) for d in countries for c,p,f in entries(d,"loan") if assessment(c,p,f,"purpose")[0] is not None]
    no_purpose = sum(assessment(c,p,f,"purpose")[0] != "stated" for c,p,f in rose)
    blocks = [block("paragraph", GAPS_INTRO), block("table", table("", gap_heads, gap_rows))]
    if rose:
        blocks.append(block("paragraph", f"For {no_purpose} of the {len(rose)} group loans that rose in 2025, "
                                         f"no purpose is stated ({len(rose)})."))
    blocks.append(block("note", SOURCES_NOTE))
    gaps = section("2 What the reports do not state about the loans and deposits", blocks)
    return [OPENING_SENTENCE, about], [key_findings, who, gaps]


def overview_page(countries, overview_doc):
    names = [d["name"] for d in countries]
    count = sum(len(d["companies"]) for d in countries)
    columns = [(d,k) for d in countries for k in ("loan","deposit")]
    widths = [""] + [d["name"]+" · "+("group loans" if k=="loan" else "deposits") for d,k in columns]
    rows = [["Companies"] + [str(len({c["name"] for c,p,f in entries(d,k)})) for d,k in columns],
            ["Loans and deposits assessed"] + [str(len(entries(d,k))) for d,k in columns],
            ["Stated in the reports searched, for how many of the loans and deposits"] + [""] * len(columns)]
    # D-173: changed from "Ending" to "Repaying"
    for key,label in (("name","Group counterparty named"),("country","Its country"),("interest","Interest for the year"),
                      ("rate","Interest rate, or how it is set"),("maturity","Maturity, or notice for withdrawing"),
                      ("early","Whether it can be repaid early; what happens if the company is sold"),("funding","Group counterparty's funding and tax (loans from abroad or from a country not stated)")):
        values = []
        for d,k in columns:
            if k=="deposit" and key=="funding":
                values.append("—")
                continue
            value,exceptions = coverage_cell(d,k,key)
            values.append(detail(value, exceptions["text"], exceptions["causes"], trace_only=True, trace_role="disclosure") if isinstance(exceptions,dict) else value)
        rows.append([label]+values)
    report_counts = []
    for d in countries:
        for k in ("loan","deposit"):
            stated,_ = coverage_cell(d,k,"interest")
            report_counts.append(f"{d['name']}, {k} interest: {stated}.")
    page1_intro, page1_sections = _overview_page1(countries)
    sec1 = section("1 Transparency of intra-group loans and deposits",[
        block("paragraph","The table shows what publicly available reports disclose about the assessed positions."),
        block("table",table("",widths,rows)),
        block("note","Several loans with the same group counterparty count once per borrowing company. "
              "A joint interest total counts as partly reported for the linked positions. Reports include company accounts, announcements and counterparties’ own accounts."),
        block("paragraph","Take-aways. "+" ".join(report_counts))])
    old = overview_doc["sections"][1]["tables"]
    by_name = {r[0]:r for r in old[0]["rows"]}
    annual, bench = [], []
    for d in countries:
        _, tax, reference, rule = by_name[d["name"]]
        benchmark, separator, rate = reference.partition(": ")
        rate_gap = overview_doc["shared_rate_gaps"]["reference"].get(d["currency"], {})
        missing_rate = rate_gap.get("causes", [])
        # Poland's older workbook uses the same profit-tax rate for deductible
        # interest. Germany's missing separate rate cannot be taken from tau_B.
        tax_gaps = [ref(c, "Shared inputs", "tau_B" if c.get("legacy") and c["country"]=="PL" else "tau_I", year=2025)
                    for c in d["companies"] if c["shared"].get("tau_I") is None]
        tax_gaps.extend(ref(c,"Lending committee","tau_I",year=2025) for c in d["companies"]
                        if c["shared"].get("tau_I") is None)
        if rule.endswith(" million " + d["currency"]):
            rule = f"{d['currency']} {rule.split(' million ')[0]} million"
        annual.append(shown(rule,"The illustration needs a 2025 reference rate and the companies’ tax rates on deductible interest. " + rate_gap.get("reason", ""),
                            tax_gaps + (missing_rate if "not known" in rate else [])))
        bench.append(shown(f"{rate} a year ({benchmark})" if separator else reference,
                          rate_gap.get("reason", ""),missing_rate))
    rule_table = table("Tax reduction by group loans paying a reference rate",[""]+names,
                       [["Tax reduction per year per 1 billion of loans in home currency"]+annual,
                        ["Underlying reference interest rate, 2025 average"]+bench])
    cp_rows = []
    # List jurisdictions of foreign counterparties before those serving only
    # domestic positions. Country codes provide a stable order within each set.
    foreign = {code(p.get("country")) for d in countries for _,p,_ in d["all_positions"]
               if code(p.get("country")) != d["country"]}
    def jurisdiction_order(row):
        cp = row[0].rsplit("(",1)[-1].rstrip(")")
        return cp not in foreign, cp
    for label, rate, _, funding in sorted(old[1]["rows"], key=jurisdiction_order):
        cp = label.rsplit("(",1)[-1].rstrip(")")
        selected = [(d,c,p) for d in countries for c,p,f in d["all_positions"] if code(p.get("country")) == cp]
        rate_gap = overview_doc["shared_rate_gaps"]["statutory"].get(cp, {})
        uncertain = [(c,p) for d,c,p in selected if p["direction"]=="loan" and d["country"]!=cp and
                     not p.get("has_funding_inputs") and not p.get("funding_from_lender_accounts")]
        gaps = [r for c,p in uncertain for r in position_refs(c,p,"funding")]
        by_home = []
        for d in countries:
            positions = [(c,p) for home,c,p in selected if home is d]
            if positions:
                loans = sum(p["direction"]=="loan" for c,p in positions)
                deposits = sum(p["direction"]=="deposit" for c,p in positions)
                parts = ([plural(loans,"group loan")+" to"] if loans else []) + ([plural(deposits,"deposit")+" of"] if deposits else [])
                subject = "a company" if len({c["name"] for c,p in positions})==1 else "companies"
                by_home.append(" and ".join(parts) + f" {subject} in {d['name']}")
        where = "; ".join(by_home)
        if rate.endswith("%") and "." in rate:
            rate = rate[:-1].rstrip("0").rstrip(".") + "%"
        cp_rows.append([label,shown(rate,rate_gap.get("reason", ""),rate_gap.get("causes", [])),where,
                        detail(funding,"Lender funding is unresolved for these positions.",gaps,trace_only=True,trace_role="partial") if gaps else funding])
    loc = table("Countries of the group counterparties of the companies assessed",
                ["Country","Corporate income tax rate","Loans and deposits","Funding of the group counterparty"],cp_rows)
    effects = []
    # D-172: Update section 1 labels
    for k,title,home,abroad in (("loan",LOANS,"Tax saving in the country: the interest is deducted from taxable profit","Tax on the interest abroad"),
                               ("deposit",DEPOSITS,"Tax on the interest earned, in the country",
                                "Tax saving abroad: the group counterparties deduct the same interest")):
        effects.append([title]+[""]*len(names))
        effects.append([COUNTERPARTIES]+[location_cell(d,k) for d in countries])
        effects.append([home]+[effect_cell(d,k,"home",True,whole=k=="loan") for d in countries])
        effects.append([abroad]+[effect_cell(d,k,"abroad",True,whole=k=="loan") for d in countries])
    assumptions_note = (" Country percentages sum available contributions for the matched companies. "
                        "A figure stays unavailable if no company supplies an amount for it. Open Why for the affected positions."
                        if any(isinstance(v,dict) and v.get("missing_contributions") for row in effects for v in row) else "")
    consequences = table("Tax consequences for the companies assessed, 2025",
                         [TAX_PERCENT_LABEL]+names,effects)
    bases = []
    for d in countries:
        n = len(d["companies"]) - len(d["tax_excluded"])
        assessed = plural(len(d["companies"]), "company", "companies")
        if d["tax_paid"] is None:
            bases.append(f"{d['name']} has no reported domestic current income tax figure for any assessed company.")
        else:
            base = f"{span(d['tax_paid'],.001)} million {d['currency']}"
            exclusion = (", excluding "+", ".join(d["tax_excluded"])) if d["tax_excluded"] else ""
            bases.append(f"{d['name']}: {base} for {n} of {assessed}{exclusion}.")
    
    # D-177: Replace the old tax tables with the rate ladder chart
    sec2 = _ladder_section(countries, overview_doc)
    
    place = ", ".join(names[:-1])+" and "+names[-1] if len(names)>1 else names[0]
    intro = ("This overview summarizes the country pages for "+place+" and covers "+plural(count,"listed company","listed companies")+
             ". A group loan is money owed to a group counterparty; a deposit is cash placed with one.")
    return document("overview", "FiLaby overview, 2025: group loans and deposits of listed companies",
                    page1_intro, page1_sections + [sec2])
