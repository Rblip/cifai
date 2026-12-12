"""Build a company web document from the same five sections as the Spain examples.

Inputs are a calculated company record and the existing publication's company statement.
Output is structured text and tables. Missing results retain the relevant source cells.
1. Link results to submitted inputs. 2. Fill the published tables, notes and appendix.
"""
from copy import deepcopy

from company import bounds, divide, scenarios, total
from country import code
from web_reference_layout import apply_layout, report_layout
from company_document import COUNTRY_NAMES, fmt, pct, rank_positions, refs

OPENING_SENTENCE = "FiLaby is a CIFAI project at Humboldt-Universität zu Berlin in which teams of students assess, from published reports, the loans and deposits between listed companies and the other companies of their multinational groups."
NOT_JUDGE_SENTENCE = "The assessment does not judge whether interest rates within the group are fair; it assesses the transparency of the intra-group loans and deposits."

# 1. Keep input evidence at the workbook's own grain: company, position and year.
# The older workbooks share the position row numbering but omit Terms, Tax paid and
# the current group leverage field. A missing field in those editions has no cell.
_TERM_ROWS = {"rate": 0, "maturity": 1, "ending_early": 2, "sale": 3}
_SHARED_ROWS = {"price": 9, "rf": 6, "mrp": 7, "beta": 8, "tau_B": 10,
                "limit_ratio": 11, "limit_threshold": 12, "min_tax": 14, "tau_I": 15}
_VALUE_ROWS = {"eps": (6, 2025), "net_income": (7, 2022), "dividends_paid": (11, 2022),
               "ebitda": (27, 2022), "ebit": (31, 2022), "da": (35, 2022),
               "cash_end": (39, 2021), "debt_external": (44, 2024),
               "int_income_total": (100, 2022), "int_expense_total": (104, 2022),
               "cur_tax": (108, 2022), "stake": (112, 2025), "grp_nd_ebitda": (113, 2025),
               "cp_int_income": (118, 2025), "cp_int_expense": (119, 2025),
               "cp_borrowing": (120, 2024), "cp_pbt": (122, 2025),
               "cp_particip": (123, 2025), "cp_tax": (124, 2025)}


def _unique(items):
    seen, result = set(), []
    for item in items:
        key = tuple(sorted(item.items()))
        if key not in seen:
            result.append(item)
            seen.add(key)
    return result


def _gap(reason, causes, text="Unavailable"):
    return dict(text=text, reason=reason, causes=_unique(causes))


def _join(items, separator=" "):
    """Keep the known part of a mixed cell and the reasons for any missing parts."""
    items = [x for x in items if x]
    text = separator.join(x["text"] if isinstance(x, dict) else x for x in items)
    gaps = [x for x in items if isinstance(x, dict) and x.get("causes")]
    if not gaps:
        return text
    reasons = list(dict.fromkeys(x["reason"] for x in gaps))
    return _gap(" ".join(reasons), [r for x in gaps for r in x["causes"]], text)


def _block(kind, value):
    return dict(type=kind, **(value if isinstance(value, dict) else {"text": value}))


def _table(headers, rows, caption=""):
    return dict(type="table", table=dict(headers=headers, rows=rows, caption=caption))


def _section(heading, blocks):
    return dict(heading=heading, blocks=blocks,
                tables=[b["table"] for b in blocks if b["type"] == "table"],
                paragraphs=[b["text"] for b in blocks if b["type"] == "paragraph"],
                notes=[b["text"] for b in blocks if b["type"] == "note"])


class _Evidence:
    def __init__(self, company):
        self.c = company
        self.rows = {(r["var"], r.get("item") or None, r["year"]): r for r in company["values"]}

    def ref(self, sheet, field, cell=None, position=None, year=None, category=None):
        return {k: v for k, v in dict(company=self.c["name"], sheet=sheet, field=field,
                                     cell=cell, position=position, year=year, category=category).items()
                if v is not None}

    def record(self, field, year=2025, position=None):
        return self.rows.get((field, position, year), {})

    def val(self, field, year=2025, position=None):
        return self.record(field, year, position).get("value")

    def value_ref(self, field, year=2025, position=None):
        r = self.record(field, year, position)
        row = r.get("row")
        category = None
        if field == "grp_nd_ebitda" and self.c.get("legacy"):
            return dict(self.ref("Values", field, year=year, category="old_template"),
                        target_version="v0.62",target_sheet="Values",target_cell="L113")
        if row is None:
            if position and position.startswith("P") and field in ("pos_end", "int_group"):
                base = 46 + 9 * (int(position[1:]) - 1)
                row = base + (year - 2021 if field == "pos_end" else 5 + year - 2022)
            elif field in _VALUE_ROWS:
                first, first_year = _VALUE_ROWS[field]
                row = first + year - first_year
        p = next((p for p in self.c["positions"] if p["id"] == position), None)
        if field == "pos_end" and p and p["balance"].get(year) is None and r.get("value") is not None:
            category = "conflict"
        elif r.get("printed") == "NOT_FOUND":
            category = "not_found"
        elif isinstance(r.get("printed"), (int, float)) and r.get("value") is None:
            category = "conflict"
        elif not r or r.get("printed") in (None, "") and r.get("value") is None:
            category = "not_entered"
        return self.ref("Values", field, "L" + str(row) if row else None, position, year, category)

    def pos_ref(self, p, field):
        col = {"country": "C", "counterparty": "B", "included_in_cash": "E",
               "booking_entity": "F", "joint_interest": "J"}[field]
        row = int(p["id"][1:]) + 5
        return self.ref("Positions", field, f"{col}{row}", p["id"])

    def term_ref(self, p, field):
        r = p["terms"].get(field) or {}
        legacy = self.c.get("legacy") and not r.get("doc_id")
        category = "old_template" if legacy else "not_found" if r.get("value") == "NOT_FOUND" else None
        row = 6 + (int(p["id"][1:]) - 1)*4 + _TERM_ROWS[field]
        ref = self.ref("Terms", field, None if legacy else f"H{row}", p["id"], category=category)
        if legacy:
            ref.update(target_version="v0.62",target_sheet="Terms",target_cell=f"H{row}")
        return ref

    def shared(self, field):
        return self.ref("Shared inputs", field, f"B{_SHARED_ROWS[field]}")

    def source(self, fields):
        return refs([self.record(*f) for f in fields])

    def unavailable(self, reason, causes, text=None):
        # D-160: Use "not known" if the reason indicates a value depends on missing data
        if text is None:
            if "depends on" in reason.lower():
                text = "not known"
            else:
                text = "not found"
        details = []
        for r in causes:
            where = r["sheet"] + ("!" + r["cell"] if r.get("cell") else " / " + r["field"])
            if r.get("target_cell"):
                where += f" (v0.62 {r['target_sheet']}!{r['target_cell']})"
            if r.get("position"):
                where += " (" + r["position"] + ")"
            if where not in details:
                details.append(where)
        return _gap(reason.rstrip(".") + ". " + ", ".join(details) + ".", causes, text)


def company_web_document(c, document):
    """Fill the standard company publication with the amounts in this calculator run."""
    e = _Evidence(c)
    layout = report_layout("company")
    year, name, cur = c["year"], c["name"], c["currency"]
    now, par, shared = c["annual"][year], c["parameters"], c["shared"]
    home = COUNTRY_NAMES.get(c["country"], c["country"])
    eps = now.get("eps")
    shares = divide(now.get("NI"), eps)
    if shares is not None and shares <= 0:
        shares = None
    main, smaller, labels = rank_positions(c["positions"])
    # D-160: Only use positions that have labels (i.e., exist at end of 2025)
    positions_with_labels = [p for p in c["positions"] if p["id"] in labels]
    ordered = lambda positions: sorted(positions, key=lambda p: (p["direction"] != "loan", labels[p["id"]]))
    loans = ordered([p for p in positions_with_labels if p["direction"] == "loan"])
    deposits = ordered([p for p in positions_with_labels if p["direction"] == "deposit"])
    money = lambda x: f"{cur} {fmt(x, 1, .001, True)} million"
    money_no_trim = lambda x: f"{cur} {fmt(x, 1, .001, False)} million"
    per = lambda x: scenarios(lambda a, b: a / b, x, shares)
    def show(value, formatter, why, causes, text=None):
        return formatter(value) if bounds(value) is not None else e.unavailable(why, causes, text)
    def add_missing(variables):
        return [e.value_ref(*v) for v in variables if e.val(*v) is None]
    share_causes = add_missing([("eps",year), ("net_income",year)])
    if shares is None and not share_causes:
        share_causes = [e.ref("Values","implied_shares",category="method")]
    def per_cell(amount, reason, causes):
        return show(per(amount), lambda x: cur + " " + fmt(x,3 if any(0 < abs(v) < .1 for v in bounds(x)) else 2),
                    reason if amount is None else "Positive shares require attributable earnings and basic earnings per share",
                    causes + (share_causes if shares is None else []))
    def term_cell(p, field):
        r = p["terms"].get(field) or {}
        if r.get("value") not in (None, "", "NOT_FOUND"):
            stated = str(r["value"])
            if any(phrase in stated.lower() for phrase in ("individual coupons unavailable", "margin is not stated")):
                source = refs([r])
                reason = "The source identifies how the rate is set but does not disclose each numeric coupon or margin"
                return e.unavailable(reason + (" ("+source+")" if source else ""),
                                     [e.ref("Source report","contractual_rate",position=p["id"],category="not_found")],stated)
            return stated
        why = str(r.get("note") or ("The submitted workbook has no dedicated loan terms sheet" if c.get("legacy")
                                    else "This contract term has no supported value"))
        return e.unavailable(why, [e.term_ref(p,field)])
    def interest_cause(p):
        r = e.record("int_group",year,p["id"])
        causes = [e.value_ref("int_group",year,p["id"])]
        if p.get("joint"):
            for other in c["positions"]:
                if other["id"] in (p.get("joint_ids") or []) and other.get("average") is None:
                    causes += add_missing([("pos_end",year-1,other["id"]),("pos_end",year,other["id"])])
        reason = r.get("note") or "Annual interest attributable to this position is unavailable"
        if r.get("value") is None and r.get("printed") not in (None, "", "NOT_FOUND"):
            reason = "The submitted figure covers a broader group of transactions than the interest on this position"
        return str(reason), causes
    def deduction_causes():
        missing = add_missing([("cur_tax",year),("int_income_total",year),("int_expense_total",year)])
        if now.get("EBITDA") is None:
            missing += add_missing([("ebitda",year),("ebit",year),("da",year)])
        missing += [e.shared(k) for k in ("tau_I","limit_ratio","limit_threshold") if shared.get(k) is None]
        return missing or [e.ref("Parameters","interest_deduction",year=year,category="method")]
    def lender_causes(p):
        if not p.get("country"):
            return [e.pos_ref(p,"country"),e.pos_ref(p,"counterparty")]
        missing = [e.ref("Shared inputs","counterparty_country_rate",position=p["id"])
                   ] if c.get("country_rates",{}).get(p["country"]) is None else []
        if p.get("is_c1"):
            missing += add_missing([(v,year,"C1") for v in ("cp_int_income","cp_int_expense","cp_pbt","cp_particip","cp_tax")])
        # Outside the chosen C1 lender the workbook has no dedicated own-
        # accounts block. A known lender name cannot resolve its funding mix.
        return missing or [e.ref("Positions","other_lender_funding",position=p["id"],category="method")]
    def company_figure(field, label, formatter=money):
        return show(e.val(field),formatter,label + " has no usable company figure",[e.value_ref(field)])
    def local_source(records):
        present = refs(records)
        if present:
            return present
        return e.unavailable("The submitted data give no source page for this figure",
                             [e.value_ref(r["var"],r["year"],r.get("item")) for r in records if r.get("var")]
                             or [e.ref("Sources","source_document",category="missing_source")])

    # 2. Use the same reading order as the published Spain company documents.
    # The calculator already classifies the positions and computes the assessment.
    stake = c.get("stake")
    # All company cards use the same three measures. A deposit provides no
    # evidence of year-end borrowing or tax saved on borrowing. An unregistered
    # position with a reported amount could be a loan and stays in the scope note.
    registered = {p["id"] for p in c["positions"]}
    unmatched = sorted({r["item"] for r in c["values"]
                        if r.get("year")==year and r.get("var") in ("pos_end","int_group")
                        and str(r.get("item") or "").startswith("P") and r["item"] not in registered
                        and (r.get("value") is not None or r.get("printed") not in (None,"","NOT_FOUND"))})
    register_refs = [e.ref("Positions","direction",f"D{5+int(pid[1:])}",position=pid,category="not_entered")
                     for pid in unmatched]
    if unmatched:
        register_note = "The Values sheet has a position amount but the register gives no direction for " + ", ".join(unmatched) + "."
    elif deposits:
        register_note = ("The submitted register lists only positions owed by the group to the company. "
                         "It does not establish that the company had no other borrowing.")
        register_refs = [e.ref("Positions","direction",f"D{5+int(p['id'][1:])}",position=p["id"],category="not_applicable")
                         for p in deposits]
    else:
        register_note = "No positions were registered. The workbook does not establish whether the company borrowed from its group."
        register_refs = [e.ref("Positions","direction","D6:D11",category="not_entered")]

    metrics = []
    for balance_metric,label,detail in ((True,"Group loans owed","At year-end"),
                                        (False,"Estimated borrower tax saving","Annual interest deduction")):
        metric = dict(label=label,detail=detail)
        if not loans:
            if unmatched or not deposits:
                metric.update(value="Unavailable",qualifier="Loan inventory unresolved")
            else:
                metric.update(value="No loans recorded" if balance_metric else "Not applicable",
                              qualifier="No borrowing in the submitted register")
            metric["trace"] = _gap(register_note, register_refs, metric["value"])
        else:
            amounts, causes, reasons = [], [], []
            for p in loans:
                amount = p["balance"].get(year) if balance_metric else p.get("home_tax_reduction")
                if bounds(amount) is not None:
                    amounts.append(amount)
                elif balance_metric:
                    causes.append(e.value_ref("pos_end",year,p["id"]))
                    reasons.append(f"{p['id']} has no supported year-end loan balance.")
                else:
                    if bounds(p.get("interest")) is None:
                        why,refs_for_position = interest_cause(p)
                        causes.extend(refs_for_position)
                        reasons.append(f"{p['id']}: {why.rstrip('.')}.")
                    if bounds(c.get("tax_rate")) is None:
                        causes.extend(deduction_causes())
                        reasons.append("The workbook does not establish the borrower's tax deduction status.")
            if unmatched:
                reasons.append(register_note)
                causes.extend(register_refs)
            value = total(amounts) if amounts else None
            metric["value"] = "Unavailable" if value is None else cur + " " + fmt(value,1,.001,True) + "m"
            if len(amounts)<len(loans) or unmatched:
                part = f"{len(amounts)} of {len(loans)} registered " + ("loan" if len(loans)==1 else "loans")
                metric["qualifier"] = ("Subtotal for " if amounts else "Available for ") + part
                if unmatched:
                    metric["qualifier"] += "; additional position direction unresolved"
                metric["trace"] = _gap(" ".join(dict.fromkeys(reasons)), causes, metric["value"])
        metrics.append(metric)

    ownership = dict(label="Parent’s stake",value="Unavailable" if stake is None else fmt(stake,1,100,True)+"%",
                     detail="Shares outstanding")
    if stake is None:
        ownership["trace"] = e.unavailable("The workbook does not establish the parent’s ownership share",[e.value_ref("stake",year)])
    metrics.append(ownership)
    parent_place = COUNTRY_NAMES.get(c.get("parent_country"), c.get("parent_country"))
    parent_name = (c.get("parent") or "") + (f" ({parent_place})" if parent_place else "")
    # D-153: Add "About this document" text
    about_text = (f"Section 1 reports the company's own figures beside its largest loan from and its largest deposit with a group counterparty; "
                 f"section 2, the break-even stake test for the largest loan from abroad (or the largest loan, if none is from abroad); "
                 f"section 3, the terms and sources of both; "
                 f"section 4, any information the company wants to add; the appendix, the other loans and deposits and the company figures used, with their sources.")
    
    # D-172: Add opening sentence and does not judge
    intro = [OPENING_SENTENCE, ""] + [NOT_JUDGE_SENTENCE, ""] + [about_text, ""] + [f"Listed in {home}. " + (f"The parent is {parent_name}. " if c.get("parent") else "") +
             (f"The group holds {pct(stake)} of the company. " if stake is not None else "") +
             (f"Per-share amounts use {fmt(shares,2,.001,True)} million shares implied by attributable profit and basic earnings per share. " if shares else "") +
             f"Amounts in {cur}.",
             f"The assessment covers borrowing and deposits between {name} and companies in its group. "
             "L identifies a borrowing and D a deposit or loan made to a group counterparty. The main positions are the largest loan and the largest deposit. Other positions appear in the appendix."]
    # D-175: Opening sentence
    if loans and deposits:
        short = ["In short: the company both borrows from its group and deposits cash with it."]
    elif loans:
        short = ["In short: the company borrows from its group."]
    elif deposits:
        short = ["In short: the company deposits cash with its group."]
    else:
        short = ["In short: the company has no group loans or deposits."]
    
    # D-175: Sentence 2 - Amounts
    # Check for loss per share
    eps_bounds = bounds(eps) if eps is not None else None
    has_loss = eps_bounds is not None and eps_bounds[1] <= 0
    
    if loans and deposits:
        # Both loan and deposit
        total_loan = now.get("S")
        total_dep = now.get("C")
        if total_loan is not None and total_dep is not None:
            loan_ps = per(total_loan)
            dep_ps = per(total_dep)
            
            # Build sentence parts
            parts = [f"It owes its group {cur} {fmt(loan_ps, 2, 1, True)} per share"]
            if not has_loss:
                loan_multiples = divide(loan_ps, eps) if eps else None
                if loan_multiples is not None:
                    parts[-1] += f", {fmt(loan_multiples, 1)} times its earnings per share"
            parts[-1] += ","
            parts.append(f"and has deposits of {cur} {fmt(dep_ps, 2, 1, True)} per share with the group")
            if not has_loss:
                dep_multiples = divide(dep_ps, eps) if eps else None
                if dep_multiples is not None:
                    parts[-1] += f", {fmt(dep_multiples, 1)} times"
            parts[-1] += "."
            
            # On net
            net_ps = divide(total_loan - total_dep, shares) if shares is not None else None
            if net_ps is not None:
                net_val = bounds(net_ps)
                if net_val is not None:
                    net_value = net_val[0] if net_val[0] == net_val[1] else (net_val[0] + net_val[1]) / 2
                    if net_value > 0:
                        parts.append(f"On net, the company owes the group {cur} {fmt(net_ps, 2, 1, True)} per share.")
                    elif net_value < 0:
                        parts.append(f"On net, the group owes the company {cur} {fmt(-net_ps, 2, 1, True)} per share.")
            
            short.append(" ".join(parts))
    elif loans:
        # Only loan
        total_loan = now.get("S")
        if total_loan is not None:
            loan_ps = per(total_loan)
            parts = [f"It owes its group {cur} {fmt(loan_ps, 2, 1, True)} per share"]
            if not has_loss:
                loan_multiples = divide(loan_ps, eps) if eps else None
                if loan_multiples is not None:
                    parts[-1] += f", {fmt(loan_multiples, 1)} times its earnings per share"
            parts[-1] += "."
            short.append(" ".join(parts))
    elif deposits:
        # Only deposit
        total_dep = now.get("C")
        if total_dep is not None:
            dep_ps = per(total_dep)
            parts = [f"It has deposits of {cur} {fmt(dep_ps, 2, 1, True)} per share with the group"]
            if not has_loss:
                dep_multiples = divide(dep_ps, eps) if eps else None
                if dep_multiples is not None:
                    parts[-1] += f", {fmt(dep_multiples, 1)} times its earnings per share"
            parts[-1] += "."
            short.append(" ".join(parts))
    if loans and c["results"].get("D1") is not None:
        # D-172: new wording
        num_loans = len(loans)
        has_deposits = bool(deposits)
        tax_amount = money(c["results"]["D1"])
        if num_loans == 1 and not has_deposits:
            short.append(f"We estimate that deducting the interest saves it about {tax_amount} of corporate income tax a year.")
        elif num_loans == 1 and has_deposits:
            # For Envases: combine with deposit interest
            if deposits and all(p.get("tax_home") is not None for p in deposits):
                effects = [bounds(p["tax_home"]) for p in deposits]
                tax_on_deposits = [sum(v[0] for v in effects),sum(v[1] for v in effects)]
                deposit_tax_amount = money_no_trim(tax_on_deposits)
                # D-172: use "the interest earned on D1" format
                deposit_ids = [labels[p["id"]] for p in deposits if p["id"] in labels]
                if deposit_ids and len(deposit_ids) == 1:
                    deposit_text = f"the interest earned on {deposit_ids[0]} adds about {deposit_tax_amount}"
                else:
                    deposit_text = f"the interest earned on the deposits adds about {deposit_tax_amount}"
                short.append(f"We estimate that deducting the interest on L1 saves it about {tax_amount} of corporate income tax a year; {deposit_text}.")
            else:
                short.append(f"We estimate that deducting the interest on L1 saves it about {tax_amount} of corporate income tax a year.")
        else:
            short.append(f"We estimate that deducting the interest on its group loans saves it about {tax_amount} of corporate income tax a year.")
    elif deposits and all(p.get("tax_home") is not None for p in deposits):
        effects = [bounds(p["tax_home"]) for p in deposits]
        tax_on_deposits = [sum(v[0] for v in effects),sum(v[1] for v in effects)]
        short.append(f"Group deposit interest added an estimated {money_no_trim(tax_on_deposits)} to domestic tax.")
    if loans:
        years = [c["annual"][y].get("S") for y in (year-2,year-1,year)]
        if all(x is not None for x in years) and years[2] != years[1]:
            change = years[2] - years[1]
            detail = f"Group loans {'rose' if change>0 else 'fell'} by {money(abs(change))} in {year}"
            if now.get("EBITDA") and now["EBITDA"] > 0:
                detail += f" ({fmt(abs(change)/now['EBITDA'],1,trim=True)} times EBITDA)"
            prev = years[1] - years[0]
            if prev:
                detail += f", following {'an increase' if prev>0 else 'a decrease'} of {money(abs(prev))} in {year-1}"
            short.append(detail + ".")
    
    # D-153: Add "Not found in..." sentence if applicable
    not_found_items = []
    # Check if purpose was not found AND there was a rise in group loans
    if loans:
        years = [c["annual"][y].get("S") for y in (year-2,year-1,year)]
        if all(x is not None for x in years) and years[2] != years[1] and years[2] > years[1]:
            # There was a rise in group loans, check if purpose is not found
            valid_purposes = [p for p in c["purposes"].values() if p.get("value") and str(p["value"]).lower() not in ("none stated", "not_found", "")]
            if not valid_purposes:
                not_found_items.append("a stated purpose of the loans")
    # Check if terms (ending_early, sale) were not found for L1
    if loans:
        l1 = loans[0]
        if l1.get("terms", {}).get("ending_early", {}).get("value") == "NOT_FOUND":
            # D-173: changed from "ended" to "repaid"
            not_found_items.append("whether L1 can be repaid early")
        if l1.get("terms", {}).get("sale", {}).get("value") == "NOT_FOUND":
            parent_name = c.get("parent") or "the parent"
            not_found_items.append(f"what happens to L1 if {parent_name} sells its stake")
        # D-157: Check if lender's country is not stated
        if not code(l1.get("country")):
            not_found_items.append("the name and country of L1's group counterparty")
    if not_found_items:
        not_found_sentence = f"Not found in the annual reports 2022–2025 and the company's announcements: " + "; ".join(not_found_items) + "."
        short.append(not_found_sentence)
    
    intro.append(" ".join(short))

    assessment = []
    def assess(label, value, basis, reason, causes, already_per=False):
        ps = value if already_per else per(value)
        used = causes + ([] if already_per or shares is not None else share_causes)
        trouble = reason if value is None or already_per else "The calculation requires a positive share count derived from attributable earnings and basic earnings per share"
        def per_amount(x):
            small_interest = label.startswith("Interest ") and any(0 < abs(v) < .2 for v in bounds(x))
            tiny_figure = any(0 < abs(v) < .05 for v in bounds(x))
            return cur+" "+fmt(x,3 if small_interest or tiny_figure else 2)
        ps_cell = show(ps,per_amount,trouble,used)
        multiple = scenarios(lambda a,b: a / b if b else None, ps, eps) if eps else None
        denom_cause = [e.value_ref("eps")] if not eps else []
        multiple_digits = 1 if label.startswith(("Share price,", "Group loans owed", "Deposits with group counterparties")) else 2
        
        # D-153: Per euro of earnings; if EPS ≤ 0, show "n.a. (loss)"
        if eps is not None and bounds(eps) is not None and bounds(eps)[0] <= 0:
            multiple_cell = "n.a. (loss)" if multiple is not None else "Unavailable"
        else:
            multiple_cell = show(multiple, lambda x: fmt(x,multiple_digits), trouble if ps is None else
                                 "Earnings per share are required and must be nonzero",used+denom_cause)
        assessment.append([label,ps_cell,multiple_cell,basis])
    assess("Earnings per share (basic)",eps,local_source([e.record("eps")]),"The company’s basic earnings per share is unavailable",[e.value_ref("eps")],True)
    assess(f"Share price, 31 December {year}",shared.get("price"),"Growth committee, assessment-date share price",
           "The growth committee’s assessment-date share price is missing",[e.shared("price")],True)
    growth = c["results"].get("A1")
    growth_reason = " ".join(c.get("growth_screen") or []) or "The growth calculation requires earnings per share, the assessment-date share price and the cost of equity"
    growth_inputs = add_missing([("eps",year)]) + [e.shared(k) for k in ("price","rf","beta","mrp") if shared.get(k) is None]
    if growth is None and c.get("growth_screen"):
        for warning in c["growth_screen"]:
            if "net income" in warning.lower():
                growth_inputs += [e.ref("Values","net_income",position=None,cell=f"L{r}",year=y,category="method") for r,y in zip(range(7,11),range(2022,2026))]
            if "agreement" in warning.lower():
                growth_inputs.append(e.ref("Entities","parent_agreement","B9",category="conflict" if any("conflict" in str(v.get("value")).lower() for v in c["entities"].values()) else "method"))
    # D-153: Handle validity screen messages
    if growth is None and c.get("growth_screen"):
        # Check which validity check failed and show the appropriate message
        validity_messages = []
        for warning in c["growth_screen"]:
            if "earnings yield" in warning.lower():
                validity_messages.append(f"n.a.: at our estimated cost of equity of {pct(par.get('r'))}, the share price contains no value from growth")
            elif "domination" in warning.lower():
                parent_name = c.get("parent") or "parent"
                validity_messages.append(f"n.a.: a domination agreement with {parent_name} sets what the other shareholders receive; the price follows the agreement, not the company's growth")
            elif "net income" in warning.lower():
                validity_messages.append("n.a.: 2025 net income was unusually low (below half the 2022–2024 average); the share price may reflect an expected recovery, not value from growth")
        
        if validity_messages:
            basis_text = validity_messages[0]  # First failing check
            # For D-153: show "n.a." in value cell with basis as the reason
            assessment.append(["of which value from growth", "n.a.", "n.a.", basis_text])
        else:
            assess("of which value from growth",growth,growth_reason if growth is None else
                   f"Estimated at a cost of equity of {pct(par['r'])}.",growth_reason,
                   growth_inputs or [e.ref("Parameters","growth_validity",category="method")],True)
    else:
        assess("of which value from growth",growth,growth_reason if growth is None else
               f"Estimated at a cost of equity of {pct(par['r'])}.",growth_reason,
               growth_inputs or [e.ref("Parameters","growth_validity",category="method")],True)
    assess(f"Borrowings outside the group (banks, bonds), end of {year}",e.val("debt_external"),
           local_source([e.record("debt_external")]),"External borrowings at year-end are unavailable",[e.value_ref("debt_external")])
    
    # D-153: Add total rows for group loans and deposits
    # Section 1 rows: total + of-which only with more than one position; single positions are listed individually
    # D-160: Use only positions that exist at end of 2025
    all_loans = [p for p in positions_with_labels if p["direction"] == "loan"]
    all_deposits = [p for p in positions_with_labels if p["direction"] == "deposit"]
    
    if len(all_loans) > 1:
        # Multiple loans: show totals and of-which, not individual positions
        total_loan_balance = total(p["balance"].get(year) for p in all_loans)
        total_loan_interest = total(p["interest"] for p in all_loans)
        
        largest_loan = max(all_loans, key=lambda p: bounds(p["balance"].get(year))[0] if bounds(p["balance"].get(year)) else 0)
        
        assess(f"Group loans owed, end of {year}", total_loan_balance, local_source([e.record("pos_end",year,p["id"]) for p in all_loans]),
               "Group loan balances are required", [e.value_ref("pos_end",year) for p in all_loans])
        
        assess(f"of which {labels[largest_loan['id']]}, the largest", largest_loan["balance"].get(year),
               local_source([e.record("pos_end",year,largest_loan["id"])]),
               "Largest loan balance is required", [e.value_ref("pos_end",year,largest_loan["id"])])
        
        total_loan_tax = total(p.get("tax_home") for p in all_loans)
        assess(f"Interest on group loans, a year", total_loan_interest, local_source([e.record("int_group",year,p["id"]) for p in all_loans]),
               "Group loan interest is required", [e.value_ref("int_group",year,p["id"]) for p in all_loans])
        
        # Add tax row for all loans
        # D-173: changed from "reduced" to "saved"
        assess("Corporate income tax saved by deducting that interest, a year",
               total_loan_tax,
               f"Estimated at {pct(c['tax_rate'])}. {money(total_loan_tax)}.",
               "Loan tax is required", [e.value_ref("tax_rate")])
    
    if len(all_deposits) > 1:
        # Multiple deposits: show totals and of-which, not individual positions
        total_deposit_balance = total(p["balance"].get(year) for p in all_deposits)
        total_deposit_interest = total(p["interest"] for p in all_deposits)
        
        largest_deposit = max(all_deposits, key=lambda p: bounds(p["balance"].get(year))[0] if bounds(p["balance"].get(year)) else 0)
        
        assess(f"Group deposits held, end of {year}", total_deposit_balance, local_source([e.record("pos_end",year,p["id"]) for p in all_deposits]),
               "Group deposit balances are required", [e.value_ref("pos_end",year) for p in all_deposits])
        
        assess(f"of which {labels[largest_deposit['id']]}, the largest", largest_deposit["balance"].get(year),
               local_source([e.record("pos_end",year,largest_deposit["id"])]),
               "Largest deposit balance is required", [e.value_ref("pos_end",year,largest_deposit["id"])])
        
        total_deposit_tax = total(p.get("tax_home") for p in all_deposits)
        assess(f"Interest on group deposits, a year", total_deposit_interest, local_source([e.record("int_group",year,p["id"]) for p in all_deposits]),
               "Group deposit interest is required", [e.value_ref("int_group",year,p["id"]) for p in all_deposits])
        
        # Add tax row for all deposits
        rate = shared.get("tau_B")
        assess("Corporate income tax on that interest, a year",
               total_deposit_tax,
               f"Estimated at {pct(rate)}. {money(total_deposit_tax)}.",
               "Deposit tax is required", [e.shared("tau_B")])
    
    handled = set()
    # Skip individual rows for position types that already have totals
    skip_loans = len(all_loans) > 1
    skip_deposits = len(all_deposits) > 1
    
    for p in ordered(main):
        pid, loan = p["id"], p["direction"] == "loan"
        members = p.get("joint_ids") or [pid]
        if pid in handled:
            continue
        # Skip individual loan/deposit rows if we already added totals
        if (loan and skip_loans) or (not loan and skip_deposits):
            handled.update(members)
            continue
        handled.update(members)
        grouped = ordered([x for x in positions_with_labels if x["id"] in members])
        for member in grouped:
            if member not in main:
                continue
            mid = member["id"]
            assess(f"{'Group loans owed' if loan else 'Deposits with group counterparties'} ({labels[mid]}), end of {year}",
                   member["balance"].get(year),local_source([e.record("pos_end",year,mid)]),
                   "The closing balance has no supported amount",[e.value_ref("pos_end",year,mid)])
        ids = " and ".join(labels[x["id"]] for x in grouped)
        amount = p.get("joint_total") if len(members)>1 else p.get("interest")
        why, ic = interest_cause(p)
        basis = why
        if amount is not None:
            if len(members)>1:
                parts = [f"Reported together for {ids}: {money(amount)}."]
                for member in grouped:
                    if member.get("interest") is not None:
                        method = str(member.get("interest_basis") or "estimated").removeprefix("estimated: ")
                        parts.append(f"{labels[member['id']]}: {money(member['interest'])} ({method}).")
                basis = " ".join(parts)
            else:
                basis = f"{p.get('interest_basis','Recorded').capitalize()}: {money(amount)}."
                if p.get("rate") is not None and p.get("average") is not None:
                    basis += f" {pct(p['rate'])} on an average balance of {money(p['average'])}."
        assess(f"Interest {'on' if loan else 'earned on'} {ids}, a year", amount,basis,why,ic)
        effects = [x.get("tax_home") for x in grouped]
        tax = None if any(v is None for v in effects) else ([sum(bounds(v)[0] for v in effects),sum(bounds(v)[1] for v in effects)])
        if loan and len(members) > 1 and set(members) == {x["id"] for x in loans} and c["results"].get("D1") is not None:
            tax = c["results"]["D1"]
        why_tax = "Annual position interest and the applicable domestic tax rate are required"
        # D-160: If interest is not found, tax is "not known" (can be estimated but input is missing)
        if amount is None:
            tax_reason = "Tax depends on interest, which is not found"
            tax_causes = ic
        else:
            tax_reason = why_tax
            tax_causes = (deduction_causes() if loan and c.get("tax_rate") is None else [])
            if not loan and shared.get("tau_B") is None:
                tax_causes.append(e.shared("tau_B"))
        rate = c["tax_rate"] if loan else shared.get("tau_B")
        # D-173: changed from "reduced" to "saved"
        assess("Corporate income tax saved by deducting that interest, a year" if loan else
               "Corporate income tax on that interest, a year",tax,
               (f"Estimated at {pct(rate)}" + (f": {money(tax)}." if tax is not None else ".") if rate is not None else why_tax),
               tax_reason, tax_causes)
    assess("Dividends paid",e.val("dividends_paid"),local_source([e.record("dividends_paid")]),"Dividends paid are unavailable",[e.value_ref("dividends_paid")])
    leverage_deps = add_missing([("cash_end",year),("debt_external",year)])
    if now.get("EBITDA") is None:
        leverage_deps += add_missing([("ebitda",year),("ebit",year),("da",year)])
    leverage_deps += [e.value_ref("pos_end",year,p["id"]) for p in positions_with_labels if p["balance"].get(year) is None]
    leverage = (f"net cash of {money(-now['NFD'])}" if now.get("NFD") is not None and now["NFD"]<0 else
                show(now.get("ND/EBITDA"),lambda x: fmt(x,1)+" times EBITDA",
                     "Company net debt divided by EBITDA requires complete positions, cash, outside borrowings and positive EBITDA",
                     leverage_deps or [e.ref("Parameters","net_debt_to_ebitda",year=year,category="method")]))
    grp = show(par.get("grpND"),lambda x: fmt(x,1)+" times EBITDA","The ultimate parent’s net-debt-to-EBITDA ratio is unavailable",
               [e.value_ref("grp_nd_ebitda")])
    sections = [_section("1 Assessment results",[_table([str(year),"Per share",{"EUR":"Per euro of earnings","PLN":"Per zloty of earnings"}.get(cur,f"Per {cur} 1 of earnings"),"Basis"],assessment),
             deepcopy(layout["growth_note"]),
             _block("paragraph",_join([f"Net debt in years of EBITDA, end of {year}. {name}:",leverage,". Parent group:",grp], " ")),
             _block("note", "Per euro of earnings: the amount per share divided by earnings per share (EPS).")])]

    method = layout["stake_method"].replace(" The test is explained in detail at [web address].","")
    all_loans = [p for p in positions_with_labels if p["direction"] == "loan"]
    # Sort by balance descending to find L1 (the largest loan)
    all_loans_sorted = sorted(all_loans, key=lambda p: (p["balance"].get(2025) is None, -(p["balance"].get(2025) or 0), p["id"]))
    loans = [p for p in all_loans if p.get("is_c1")]
    non_c1_loan_labels = [labels[p["id"]] for p in all_loans if not p.get("is_c1")]
    note_text = ""
    # D-158: Check if C1 is not L1 (the largest loan)
    if non_c1_loan_labels:
        # Check if C1 is not the first (largest) loan when sorted by balance
        l1_is_c1 = all_loans_sorted[0].get("is_c1") if all_loans_sorted else False
        if not l1_is_c1 and loans:
            # C1 is not L1, so use D-158 wording
            c1_label = labels[loans[0]["id"]]
            # Format loan labels with proper conjunction
            if len(non_c1_loan_labels) == 1:
                non_c1_str = non_c1_loan_labels[0]
            else:
                # For 2+ items, join with commas and 'and' before the last
                non_c1_str = ", ".join(non_c1_loan_labels[:-1]) + " and " + non_c1_loan_labels[-1]
            # Determine if C1 is from abroad
            c1_country = loans[0].get("country")
            home_country = c["country"]
            c1_from_abroad = code(c1_country) != code(home_country) if c1_country else False
            # Handle plural for multiple non-C1 loans
            other_loans = "loans" if len(non_c1_loan_labels) > 1 else "loan"
            are_is = "are" if len(non_c1_loan_labels) > 1 else "is"
            if c1_from_abroad:
                note_text = f"The test covers the largest loan from abroad, {c1_label}; the other group {other_loans}, {non_c1_str}, {are_is} not tested."
            else:
                note_text = f"The test covers the largest loan; the other group {other_loans}, {non_c1_str}, {are_is} listed in the appendix."
        else:
            # Format loan labels with proper conjunction
            if len(non_c1_loan_labels) == 1:
                loan_str = non_c1_loan_labels[0]
            else:
                # For 2+ items, join with commas and 'and' before the last
                loan_str = ", ".join(non_c1_loan_labels[:-1]) + " and " + non_c1_loan_labels[-1]
            other_loans = "loans" if len(non_c1_loan_labels) > 1 else "loan"
            are_is = "are" if len(non_c1_loan_labels) > 1 else "is"
            note_text = f"The test covers the largest loan; the other group {other_loans}, {loan_str}, {are_is} listed in the appendix."
    stake_blocks = [_block("paragraph",method + (" " + note_text if note_text else ""))]
    stake_headers = ["Group loan","Group's stake in the borrowing company","Per 100 of interest: tax saved by the borrowing company",
                     "Per 100 of interest: tax paid by the group counterparty","Break-even group stake","Does it lower the group's tax?"]
    stake_footnote = "Break-even group stake equals the group’s share of the counterparty tax divided by the tax saved by the borrower, both per 100 of interest."
    if loans:
        stake_rows, assumptions = [], []
        for p in loans:
            tax = c["tax_rate"]
            lcauses = lender_causes(p) if p.get("lender_tax") is None else []
            tcauses = deduction_causes() if tax is None else []
            why = "The test needs the tax saved by the borrower and the tax attributable to the lender"
            th = show(p.get("break_even"),pct,why,lcauses+tcauses or [e.ref("Parameters","break_even",position=p["id"],category="method")])
            if p.get("break_even_note"):
                conditional = p.get("break_even_if_deductible")
                if conditional is not None:
                    th = f"{pct(conditional)} if fully deductible. {p['break_even_note']}"
            if bounds(p.get("break_even")) and bounds(p["break_even"])[0]>1:
                th = "above 100% (not reached at any stake)"
            outcome = {"above":"Yes","below":"No","equal":"No change"}.get(p.get("outcome"))
            if outcome is None:
                if bounds(p.get("break_even")) and stake is not None:
                    uncertain = lender_causes(p) if p.get("lender_tax") is None or bounds(p["lender_tax"])[0] != bounds(p["lender_tax"])[1] else []
                    if bounds(tax) and bounds(tax)[0] != bounds(tax)[1]:
                        uncertain += deduction_causes()
                    outcome = e.unavailable("The group’s stake falls within the possible break-even range, so the tax comparison has no single outcome",
                                            uncertain or [e.ref("Parameters","break_even",position=p["id"],category="method")],
                                            "Not known")
                else:
                    # D-157: If lender's country is not stated, use "Not known"
                    text = "Not known" if not code(p.get("country")) else "not found"
                    outcome = e.unavailable("The actual stake cannot be compared with a supported break-even stake",
                        lcauses+tcauses+([e.value_ref("stake")] if stake is None else []) or [e.ref("Parameters","break_even",position=p["id"],category="method")],
                        text)
            stake_rows.append([labels[p["id"]],show(stake,pct,"The group’s stake in the borrower is unavailable",[e.value_ref("stake")]),
                               show(tax,lambda x:fmt(x,2,100,True),"The domestic tax saved per 100 of interest is unavailable",tcauses),
                               show(p.get("lender_tax"),lambda x:fmt(x,2,100,True),"The lender's country or applicable tax rate is unresolved",lcauses),th,outcome])
            assumptions.append(f"{labels[p['id']]}: {p.get('lender_tax_basis') or 'The counterparty tax is unresolved'}. " +
                               (f"Group ownership of the counterparty: {pct(p['owner_share'])} ({p['owner_share_basis']})." if p.get("owner_share") is not None else ""))
        stake_blocks += [_table(stake_headers,stake_rows),_block("note"," ".join([stake_footnote]+assumptions))]
    else:
        no_loan = _gap("The submitted Positions sheet records no borrowing from a group counterparty.",
                       [e.ref("Positions","direction","D6:D11",category="not_applicable")],
                       "Not applicable. The company records no borrowing from a group counterparty.")
        if unmatched or not deposits:
            no_loan = _gap(register_note,register_refs,"Unavailable. The submitted register does not establish a loan inventory.")
        no_loan["output"] = "Break-even stake test"
        no_loan_table = _table(stake_headers,[[no_loan,"","","","",""]])
        no_loan_table["table"]["spans"] = {"0,0":6}
        stake_blocks += [no_loan_table,_block("note",stake_footnote)]
    sections.append(_section("2 The break-even stake test",stake_blocks))

    def pos_table(items):
        rows = []
        for p in ordered(items):
            pid=p["id"]
            years = []
            for y in range(year-4,year+1):
                balance = p["balance"].get(y)
                if balance is not None:
                    # State the currency and magnitude alongside the first visible balance.
                    display = fmt(balance,3,.001,True) if years else money(balance)
                    years.append(f"{y}: {display}")
            missing = [y for y in range(year-4,year+1) if p["balance"].get(y) is None]
            hist = "; ".join(years)
            if missing:
                hist = e.unavailable("No supported balance for the listed years",
                      [e.value_ref("pos_end",y,pid) for y in missing],
                      (hist+"; " if hist else "") + ", ".join(map(str,missing))+": unavailable")
            pos_name = str(p["name"])
            if not p.get("named") and pos_name.lower().startswith("not named:"):
                pos_name = pos_name.split(":",1)[1].strip()
            country_name = COUNTRY_NAMES.get(p.get("country"),p.get("country"))
            cp = pos_name + (f" ({country_name})" if country_name and country_name.casefold() not in pos_name.casefold() else "")
            if p.get("named") and str(p["name"]).casefold()==str(c.get("parent","")).casefold():
                cp += ", the parent"
            elif "cash pool" in str(p.get("note") or "").casefold():
                cp += ", cash pool"
            if not p.get("country") or not p.get("named"):
                causes = ([e.pos_ref(p,"counterparty")] if not p.get("named") else []) + ([e.pos_ref(p,"country")] if not p.get("country") else [])
                cp=e.unavailable("The company records no verified "+("counterparty name or country" if not p.get("country") and not p.get("named") else ("counterparty country" if not p.get("country") else "counterparty name")),
                                 causes,cp+(" (country unconfirmed)" if not p.get("country") else ""))
            why, ic=interest_cause(p)
            interest_cell=show(p.get("interest"),money,why,ic)
            if p.get("joint_ids"):
                # The teaching position table reports the source disclosure. Its
                # economic assessment uses the separately labelled estimates.
                joint_rows=[r for r in c["values"] if r["var"]=="int_group" and r["year"]==year and r.get("item") in p["joint_ids"]]
                inc=[e.ref("Values","separately_reported_interest",f"L{r['row']}",r["item"],year,"not_found")
                     for r in joint_rows if r.get("printed")=="NOT_FOUND"]
                if inc:
                    detail = "The report states only combined interest for "+", ".join(p["joint_ids"])+"."
                    if p.get("interest") is not None:
                        detail += f" The calculator estimates {money(p['interest'])} for {labels[pid]}."
                    interest_cell=e.unavailable(detail,inc,"Not separately reported")
            source_records = [r for r in c["values"] if r.get("item")==pid and r["var"] in ("pos_end","int_group") and r.get("value") is not None] + list(p["terms"].values())
            # D-153: Change column to "Other terms" and combine ending_early and sale
            other_terms = _join([term_cell(p,"ending_early"), term_cell(p,"sale")], "; ")
            rows.append([labels[pid],cp,hist,per_cell(p["balance"].get(year),"The closing position balance is unavailable",[e.value_ref("pos_end",year,pid)]),
                         term_cell(p,"rate"),interest_cell,term_cell(p,"maturity"),
                         other_terms,local_source(source_records)])
        return _table(["ID","Group counterparty (country)","Amount, end of year","Per share","Interest rate, a year",
                       f"Interest for {year}","Maturity or notice" if deposits else "Maturity","Other terms","Source"],rows)
    
    # D-153: Helper function for per euro of earnings
    def per_euro_of_earnings(per_share_val, eps_val):
        from company_document import bounds
        # If per_share_val is a detail object, extract the value
        if isinstance(per_share_val, dict) and "text" in per_share_val:
            per_share_val = per_share_val.get("text")
        # Try to parse the value - handle strings like "EUR 0.75" or "0.75"
        try:
            if isinstance(per_share_val, str):
                # Extract the numeric part from strings like "EUR 0.75" or "0.75"
                parts = per_share_val.split()
                # Find the first part that looks like a number
                per_val_str = None
                for part in parts:
                    if part.replace(".", "").replace(",", "").replace("-", "").isdigit():
                        per_val_str = part
                        break
                per_val = float(per_val_str.replace(",", "")) if per_val_str else None
            elif isinstance(per_share_val, (int, float)):
                per_val = float(per_share_val)
            else:
                per_val = None
        except:
            per_val = None
        try:
            if isinstance(eps_val, str):
                eps_num = float(eps_val.split()[0].replace(",", ""))
            elif isinstance(eps_val, (int, float)):
                eps_num = float(eps_val)
            else:
                eps_num = None
        except:
            eps_num = None
        if eps_num is not None and eps_num <= 0:
            return "n.a. (loss)" if per_val is not None else "Unavailable"
        elif per_val is not None and eps_num is not None:
            return fmt(per_val / eps_num, digits=1)
        else:
            return "Unavailable"
    
    # D-153: Appendix table with per euro of earnings column
    def appendix_table(items):
        rows = []
        for p in ordered(items):
            pid=p["id"]
            pos_name = str(p["name"])
            if not p.get("named") and pos_name.lower().startswith("not named:"):
                pos_name = pos_name.split(":",1)[1].strip()
            country_name = COUNTRY_NAMES.get(p.get("country"),p.get("country"))
            cp = pos_name + (f" ({country_name})" if country_name and country_name.casefold() not in pos_name.casefold() else "")
            if p.get("named") and str(p["name"]).casefold()==str(c.get("parent","")).casefold():
                cp += ", the parent"
            elif "cash pool" in str(p.get("note") or "").casefold():
                cp += ", cash pool"
            # D-153: Per euro of earnings
            per_share_val = per_cell(p["balance"].get(year),"The closing position balance is unavailable",[e.value_ref("pos_end",year,pid)])
            per_euro = per_euro_of_earnings(per_share_val, eps)
            rows.append([labels[pid],cp,money(p["balance"].get(year)),per_share_val,
                         per_euro, term_cell(p,"rate"), local_source([r for r in c["values"] if r.get("item")==pid and r["var"] in ("pos_end","int_group") and r.get("value") is not None])])
        return _table(["ID","Group counterparty (country)",f"Amount, end of {year}","Per share","Per euro of earnings","Interest rate, a year","Source"],rows)
    section3=[]
    if main:
        section3.append(pos_table(main))
    else:
        section3.append(_block("paragraph","There are no recorded main group positions."))
    if any(p["balance"].get(year) is None for p in positions_with_labels):
        section3.append(_block("note",e.unavailable("The assessment requires a closing balance for every position.",
            [e.value_ref("pos_end",year,p["id"]) for p in positions_with_labels if p["balance"].get(year) is None],
            "All recorded positions are shown because their share of gross closing balances cannot be calculated.")))
    else:
        section3.append(_block("note","Positions are ranked by gross year-end balances. Source IDs refer to the team’s source register."))
    details=document["sections"][2].get("notes",[])
    purposes=[s for s in details if s.startswith(("Purpose in ", "In 20", "In the same year", "in the same year", "Purpose: "))]
    if purposes:
        # Separate purposes from year sentences
        purpose_strings = [s for s in purposes if s.startswith(("Purpose in ", "Purpose: "))]
        year_strings = [s for s in purposes if s.startswith(("In 20", "In the same year", "in the same year"))]
        
        # Process purpose strings: strip "Purpose: " prefix
        purpose_strings = [s.replace("Purpose: ", "") if s.startswith("Purpose: ") else s for s in purpose_strings]
        
        # Sort year strings by year in descending order and fix capitalization
        import re
        def get_year(s):
            match = re.search(r'as the rise of (\d{4})', s)
            return int(match.group(1)) if match else 0
        
        year_strings_sorted = sorted(year_strings, key=get_year, reverse=True)
        # Fix capitalization: first starts with "In", rest with "in"
        for i, s in enumerate(year_strings_sorted):
            if s.startswith("in "):
                if i == 0:
                    year_strings_sorted[i] = "In " + s[3:]
            elif s.startswith("In "):
                if i > 0:
                    year_strings_sorted[i] = "in " + s[3:]
        
        # Join purpose strings with space, year sentences with semicolon
        joined_purposes = " ".join(purpose_strings) if purpose_strings else ""
        # Add period only to the last year string
        if year_strings_sorted:
            year_strings_with_period = year_strings_sorted[:-1] + [year_strings_sorted[-1] if year_strings_sorted[-1].endswith('.') else year_strings_sorted[-1] + '.']
            joined_years = "; ".join(year_strings_with_period) if year_strings_with_period else ""
        else:
            joined_years = ""
        
        # Combine: if there are purpose strings, use them; otherwise add "None found."
        if joined_purposes or joined_years:
            prefix = "Purpose stated by the company. "
            if not purpose_strings and joined_years:
                prefix += "None found. "
            # Combine purposes and year sentences
            if joined_purposes and joined_years:
                joined = joined_purposes + "; " + joined_years
            elif joined_years:
                joined = joined_years
            else:
                joined = joined_purposes
            section3.append(_block("paragraph", prefix + joined))
        else:
            section3.append(_block("paragraph",e.unavailable("The workbook gives no company statement explaining the purpose of the funding.",
                                [e.ref("Entities","stated_purpose","B16:B19")],"Purpose stated by the company. None found.")))
    else:
        section3.append(_block("paragraph",e.unavailable("The workbook gives no company statement explaining the purpose of the funding.",
                            [e.ref("Entities","stated_purpose","B16:B19")],"Purpose stated by the company. None found.")))
    # D-153: Terms paragraph - state what is found, then "Not found: ..." for missing terms
    terms_found = []
    terms_not_found = []
    # Use "it" instead of label if there's only one main position
    use_it = len(main) == 1
    label_it = "it" if use_it else labels.get(main[0]["id"]) if main else "it"
    
    for p in ordered(main):
        # Maturity
        maturity = p["terms"].get("maturity") or {}
        if maturity.get("value") not in (None, "", "NOT_FOUND"):
            terms_found.append(f"{labels[p['id']]} is {maturity.get('value')}")
        else:
            terms_not_found.append(f"the maturity of {labels[p['id']]}")
        # Early repayment
        early = p["terms"].get("ending_early") or {}
        if early.get("value") not in (None, "", "NOT_FOUND"):
            terms_found.append(f"{labels[p['id']]}: early repayment or withdrawal: {early.get('value')}")
        else:
            # D-173: changed from "ended" to "repaid"
            terms_not_found.append(f"whether {label_it} can be repaid early")
        # Sale/change of control
        sale = p["terms"].get("sale") or {}
        if sale.get("value") not in (None, "", "NOT_FOUND"):
            terms_found.append(f"{labels[p['id']]}: change of control: {sale.get('value')}")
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
    section3.append(_block("paragraph", terms_text))
    # D-153: Add table note for Other terms column
    # D-173: changed from "end" to "repaid"
    section3.append(_block("note", "Other terms: whether the position can be repaid early, and what happens to it if the company is sold."))
    included=[p for p in deposits if str(p.get("included_in_cash") or "").upper()=="Y"]
    unknown_cash=[p for p in deposits if str(p.get("included_in_cash") or "").upper() not in ("Y","N")]
    cash=now.get("cash")
    bank=None if cash is None or unknown_cash or any(p["balance"].get(year) is None for p in included) else cash-sum(p["balance"][year] for p in included)
    bank_causes=add_missing([("cash_end",year)]) + [e.value_ref("pos_end",year,p["id"]) for p in included if p["balance"].get(year) is None] + [e.pos_ref(p,"included_in_cash") for p in unknown_cash]
    bank_cell=show(bank,money,"Cash outside group deposits requires the cash balance and the amount of each group deposit included in it",bank_causes)
    section3.append(_block("paragraph",_join(["Own cash. Cash at banks outside the group at year-end:",bank_cell])))
    sections.append(_section("3 The largest loan and deposit, and sources", section3))
    statement=document["sections"][3].get("paragraphs",[]) or ["No company statement was supplied."]
    sections.append(_section("4 Information from the company",[_block("paragraph",v) for v in statement]))

    appendix = [appendix_table(smaller)] if smaller else [_block("paragraph","All recorded positions are listed in section 3.")]
    figures = [["Earnings per share; dividends paid",
               _join([company_figure("eps","Basic earnings per share",lambda x:cur+" "+fmt(x)),company_figure("dividends_paid","Dividends paid")],"; "),
               local_source([e.record("eps"),e.record("dividends_paid")])],
              [f"Cash; borrowings from banks and bondholders, end of {year}",
               _join([bank_cell,company_figure("debt_external","Outside borrowings")],"; "),
               local_source([e.record("debt_external"),e.record("cash_end")]+[e.record("pos_end",year,p["id"]) for p in included])],
              [f"Share price, 31 December {year}",show(shared.get("price"),lambda x:cur+" "+fmt(x),"Assessment-date closing price is missing",[e.shared("price")]),"Growth committee, share price"]]
    # D-153: Add deduction row to company figures
    usable_value = now.get("usable")
    saves_tax_value = now.get("savesTax")
    if usable_value == "doubtful" or saves_tax_value == "may not save tax":
        deduction_text = "not certain: may not save tax"
    elif usable_value == "usable" or saves_tax_value == "saves tax":
        deduction_text = "yes: the company pays corporate income tax, and its interest is below the legal cap (30% of EBITDA)"
    else:
        deduction_text = usable_value or "Unavailable"
    # D-172: changed from "reduce" to "save"
    figures.append(["Does deducting the interest save tax in 2025?", deduction_text,
                   local_source([e.record("cur_tax"),e.record("int_expense_total"),e.record("int_income_total")])])
    agreement=next((v for k,v in c["entities"].items() if k.startswith("agreement with")), {})
    if agreement.get("value") and "conflict" not in str(agreement["value"]).lower():
        agreement_val=str(agreement["value"])
    else:
        conflict=bool(agreement.get("value"))
        agreement_val=e.unavailable(str(agreement.get("value") or "The agreement and years in force were not established"),
                    [e.ref("Entities","parent_agreement","B9",category="conflict" if conflict else None)])
    figures.append(["Domination or profit-transfer agreement",agreement_val,local_source([agreement])])
    figures.append([f"EBITDA, {year}",show(now.get("EBITDA"),money,"EBITDA requires reported EBITDA or both EBIT and depreciation and amortisation",add_missing([("ebitda",year),("ebit",year),("da",year)])),
               local_source([e.record("ebitda")] if e.val("ebitda") is not None else [e.record("ebit"),e.record("da")])])
    if loans:
        fields=("cp_int_income","cp_int_expense","cp_pbt","cp_particip","cp_tax")
        for p in loans:
            if p.get("has_funding_inputs"):
                v=_join(["Equity-funded share",show(par.get("theta"),pct,"Lender funding requires the lender’s own interest income and expense",add_missing([("cp_int_income",year,"C1"),("cp_int_expense",year,"C1")])),
                         "Tax on profit",show(par.get("tauL"),pct,"Lender tax requires its own adjusted profit and current tax",add_missing([(f,year,"C1") for f in fields[2:]])+[e.shared("min_tax")])])
                sr=local_source([e.record(f,year,"C1") for f in fields])
            elif p.get("lender_tax_basis")=="home statutory rate assumed":
                v = f"{pct(p['lender_tax'])}, using the home statutory rate for this domestic group lender."
                # Collection of own-account figures is restricted to C1. A
                # statutory assumption for another lender is already a result.
                statement = str(p.get("note") or "")
                if "own accounts at" in statement.lower():
                    v += " " + statement.split(";")[-1].strip().capitalize().rstrip(".") + "."
                sr = f"Positions!I{5+int(p['id'][1:])}; Shared inputs, home tax rate"
            else:
                causes=lender_causes(p)
                if p.get("is_c1"):
                    causes+=add_missing([(f,year,"C1") for f in fields])
                reason="The workbook has no verified funding breakdown for this group lender"
                v=e.unavailable(reason,causes, str(p.get("lender_tax_basis") or "Funding and tax unavailable") + ". Funding breakdown unavailable.")
                sr=refs([e.record(f,year,"C1") for f in fields]) if p.get("is_c1") else ""
                if not sr:
                    sr=e.unavailable(reason,causes)
            label = ("Group counterparty's funding and tax (for the break-even stake test)" if len(loans)==1 and not deposits
                     else "Funding and tax of the group counterparty of "+labels[p["id"]])
            figures.append([label,v,sr])
    appendix.append(_table(["Company figures","Value","Source"],figures))
    appendix.append(_block("note","Source identifiers refer to the documents listed in section 3 and the source register."))
    glossary = deepcopy(layout["glossary"])
    if any("cash pool" in str(p.get("note") or "").casefold().replace("-"," ") for p in positions_with_labels):
        at = next(i for i,run in enumerate(glossary["runs"]) if run["text"]=="Cost of equity:")
        glossary["runs"][at:at] = [dict(text="Cash pool:",style="italic"),
                                   dict(text=" spare cash of group companies, placed with one of them. ",style="plain")]
        glossary["text"] = "".join(run["text"] for run in glossary["runs"])
    appendix.append(glossary)
    sections.append(_section("Appendix Other loans and deposits", appendix))
    for section in sections:
        for block in section["blocks"]:
            if block.get("causes") and "output" not in block:
                label = block["text"].split(".",1)[0].split(":",1)[0]
                if label.startswith("Net debt in years of EBITDA"):
                    label = "Company and parent net debt / EBITDA"
                elif label.startswith("All recorded positions"):
                    label = "Main positions by gross year-end balance"
                block["output"] = label
    return apply_layout(dict(title=f"{name}, {year}",intro=intro,sections=sections,metrics=metrics),"company")
