"""Generate the D-175 'In short' paragraph for company documents.

This module provides a single function to generate the in_short paragraph
according to D-175 specification, used by both web and PDF generation.
"""

from company import num, divide, bounds, scenarios
from company_document import rank_positions, number_to_words, fmt
from country import code


def in_short_paragraph(c, year=2025):
    """Generate the D-175 in_short paragraph for a company.
    
    Args:
        c: Company data dict from read_company or read_available_company
        year: The year to use (default 2025)
    
    Returns:
        List of strings forming the in_short paragraph sentences
    """
    now = c["annual"][year]
    cur = c["currency"]
    home = c.get("country", "")
    eps = now.get("eps")
    ni = now.get("NI")
    
    # Calculate shares from NI and EPS
    shares = divide(ni, eps) if ni is not None and eps is not None else None
    if shares is not None and shares <= 0:
        shares = None
    
    def per(amount):
        """Convert amount to per-share."""
        if amount is None or shares is None:
            return None
        return divide(amount, shares)
    
    # Determine loss
    eps_bounds = bounds(eps) if eps is not None else None
    has_loss = eps_bounds is not None and eps_bounds[0] <= 0
    
    # Get positions
    main, smaller, labels = rank_positions(c["positions"])
    live = [p for p in c["positions"] if p["balance"].get(year) not in (None, 0)]
    loans = [p for p in live if p["direction"] == "loan"]
    deposits = [p for p in live if p["direction"] == "deposit"]
    
    short = []
    
    # SENTENCE 1: Opening
    if loans and deposits:
        short.append("In short: the company both borrows from its group and deposits cash with it.")
    elif loans:
        short.append("In short: the company borrows from its group.")
    elif deposits:
        short.append("In short: the company deposits cash with its group.")
    else:
        short.append("In short: the company has no group loans or deposits.")
    
    # SENTENCE 2: Amounts
    if loans and deposits:
        total_loan = now.get("S")
        total_dep = now.get("C")
        
        if total_loan is not None and total_dep is not None:
            loan_ps = per(total_loan)
            dep_ps = per(total_dep)
            
            parts = [f"It owes its group {cur} {fmt(loan_ps, 2, 1, False)} per share"]
            if not has_loss:
                loan_multiples = divide(loan_ps, eps)
                if loan_multiples is not None:
                    parts[-1] += f", {fmt(loan_multiples, 1)} times its earnings per share"
            parts[-1] += ","
            parts.append(f"and has deposits of {cur} {fmt(dep_ps, 2, 1, False)} per share with the group")
            if not has_loss:
                dep_multiples = divide(dep_ps, eps)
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
                        parts.append(f"On net, the company owes the group {cur} {fmt(net_ps, 2, 1, False)} per share.")
                    elif net_value < 0:
                        parts.append(f"On net, the group owes the company {cur} {fmt(-net_ps, 2, 1, False)} per share.")
            
            short.append(" ".join(parts))
    elif loans:
        total_loan = now.get("S")
        if total_loan is not None:
            loan_ps = per(total_loan)
            parts = [f"It owes its group {cur} {fmt(loan_ps, 2, 1, False)} per share"]
            if not has_loss:
                loan_multiples = divide(loan_ps, eps)
                if loan_multiples is not None:
                    parts[-1] += f", {fmt(loan_multiples, 1)} times its earnings per share"
            parts[-1] += "."
            short.append(" ".join(parts))
    elif deposits:
        total_dep = now.get("C")
        if total_dep is not None:
            dep_ps = per(total_dep)
            parts = [f"It has deposits of {cur} {fmt(dep_ps, 2, 1, False)} per share with the group"]
            if not has_loss:
                dep_multiples = divide(dep_ps, eps)
                if dep_multiples is not None:
                    parts[-1] += f", {fmt(dep_multiples, 1)} times its earnings per share"
            parts[-1] += "."
            short.append(" ".join(parts))
    
    # SENTENCE 3: Tax
    taxword = "income taxes" if home == "Germany" else "corporate income tax"
    
    def pct_of_ni(amount):
        """Calculate percentage of net income."""
        if ni is None or ni <= 0 or has_loss:
            return None
        pct_val = divide(amount, ni)
        if pct_val is not None:
            pct_val_100 = bounds(pct_val)[0] * 100
            if pct_val_100 >= 1:
                return f"about {int(round(pct_val_100))}% of its net income"
            elif pct_val_100 > 0:
                return "less than 1% of its net income"
        return None
    
    tax_parts = []
    
    # Get all positions that exist at year-end (have labels)
    positions_with_labels = [p for p in c["positions"] if p["id"] in labels]
    
    # Loans with known interest
    loan_interest_known = [p for p in positions_with_labels if p["direction"] == "loan" and p.get("interest") is not None]
    loan_interest_unknown = [p for p in positions_with_labels if p["direction"] == "loan" and p.get("interest") is None]
    
    if loan_interest_known:
        # Determine loan reference for "on ..."
        if len(loan_interest_known) == 1 and len(loans) == 1 and not deposits:
            loan_ref = ""
        elif len(loan_interest_known) == 1:
            loan_ref = f" on {labels[loan_interest_known[0]['id']]}"
        else:
            loan_ref = " on its group loans"
        
        total_tax_saved = sum(p.get("tax_home") or 0 for p in loan_interest_known)
        
        # Format tax amount: one decimal below 100 million
        # total_tax_saved is in thousands, so divide by 1000 to get millions
        tax_million = divide(total_tax_saved, 1000)
        if tax_million is not None:
            if tax_million < 100:
                tax_amount_str = f"{cur} {fmt(tax_million, 1, 1, True)} million"
            else:
                tax_amount_str = f"{cur} {fmt(tax_million, 0, 1, True)} million"
        else:
            tax_amount_str = f"{cur} {fmt(total_tax_saved, 0, 0.001, True)}"
        
        pct_clause = pct_of_ni(total_tax_saved)
        
        if pct_clause:
            loan_tax_part = f"We estimate that deducting the interest{loan_ref} saves it about {tax_amount_str} of {taxword} a year, {pct_clause}"
        else:
            loan_tax_part = f"We estimate that deducting the interest{loan_ref} saves it about {tax_amount_str} of {taxword} a year"
        tax_parts.append(loan_tax_part + ".")
    
    if loan_interest_unknown:
        if len(loan_interest_unknown) == 1:
            unknown_ref = labels[loan_interest_unknown[0]['id']]
        else:
            unknown_ref = "its group loans"
        tax_parts.append(f"The tax saved by deducting the interest on {unknown_ref} is not known.")
    
    # Deposits with known interest
    dep_interest_known = [p for p in main if p["direction"] == "deposit" and p.get("interest") is not None]
    dep_interest_unknown = [p for p in main if p["direction"] == "deposit" and p.get("interest") is None]
    
    if dep_interest_known:
        total_tax_deposit = sum(p.get("tax_home") or 0 for p in dep_interest_known)
        
        # Format tax amount: one decimal below 100 million
        # total_tax_deposit is in thousands, so divide by 1000 to get millions
        tax_million = divide(total_tax_deposit, 1000)
        if tax_million is not None:
            if tax_million < 100:
                tax_amount_str = f"{cur} {fmt(tax_million, 1, 1, False)} million"
            else:
                tax_amount_str = f"{cur} {fmt(tax_million, 0, 1, True)} million"
        else:
            tax_amount_str = f"{cur} {fmt(total_tax_deposit, 0, 0.001, True)} million"
        
        # Determine deposit reference
        if len(dep_interest_known) == 1 and len(deposits) == 1:
            dep_ref = f" on {labels[dep_interest_known[0]['id']]}"
        elif len(dep_interest_known) == 1:
            dep_ref = f" on {labels[dep_interest_known[0]['id']]}"
        else:
            dep_ref = " on its deposits"
        
        pct_clause = pct_of_ni(total_tax_deposit)
        
        # Append to loan tax sentence or create new one
        if tax_parts and tax_parts[-1].startswith("We estimate that deducting"):
            if pct_clause:
                tax_parts[-1] = tax_parts[-1].rstrip('.') + f"; the interest earned{dep_ref} adds about {tax_amount_str} of tax, {pct_clause}."
            else:
                tax_parts[-1] = tax_parts[-1].rstrip('.') + f"; the interest earned{dep_ref} adds about {tax_amount_str} of tax."
        else:
            if pct_clause:
                tax_parts.append(f"We estimate that the interest earned{dep_ref} adds about {tax_amount_str} of {taxword} a year, {pct_clause}.")
            else:
                tax_parts.append(f"We estimate that the interest earned{dep_ref} adds about {tax_amount_str} of {taxword} a year.")
    
    if dep_interest_unknown:
        if len(dep_interest_unknown) == 1:
            unknown_ref = labels[dep_interest_unknown[0]['id']]
        else:
            unknown_ref = "its deposits"
        tax_parts.append(f"The tax on the interest earned on {unknown_ref} is not known.")
    
    short.extend(tax_parts)
    
    # SENTENCE 4: Flows
    purposes_data = c["purposes"]
    
    for y in [year, year-1]:
        if y < 2022:
            continue
        curr = c["annual"].get(y)
        prev = c["annual"].get(y-1)
        if curr is None or prev is None:
            continue
        
        label = curr.get("label")
        if label not in ("P", "I", "M", "U"):
            continue
        
        # Calculate changes
        loan_change = (curr.get("S") or 0) - (prev.get("S") or 0)
        dep_change = (curr.get("C") or 0) - (prev.get("C") or 0)
        
        # Net flow for D-175: net change in net debt = loan_change + dep_change
        net_flow = loan_change + dep_change
        
        # Check if each change is >= 5% of the absolute net flow
        parts = []
        if loan_change > 0 and abs(loan_change) >= 0.05 * abs(net_flow):
            parts.append(f"its group loans rose by {cur} {fmt(loan_change, 0, 0.001, True)} million")
        elif loan_change < 0 and abs(loan_change) >= 0.05 * abs(net_flow):
            parts.append(f"its group loans fell by {cur} {fmt(abs(loan_change), 0, 0.001, True)} million")
        
        if dep_change < 0 and abs(dep_change) >= 0.05 * abs(net_flow):
            parts.append(f"it withdrew {cur} {fmt(abs(dep_change), 0, 0.001, True)} million from its deposits with the group")
        elif dep_change > 0 and abs(dep_change) >= 0.05 * abs(net_flow):
            parts.append(f"its deposits with the group rose by {cur} {fmt(dep_change, 0, 0.001, True)} million")
        
        if not parts:
            continue
        
        # Calculate net flow in EBITDA
        net_ebitda = divide(abs(net_flow), curr.get("EBITDA")) if curr.get("EBITDA") and net_flow != 0 else None
        
        if len(parts) == 1:
            part = parts[0]
            if part.startswith("its group loans"):
                flow_text = f"Its {part[4:]} in {y}"  # Remove "its " (4 chars)
            elif part.startswith("it withdrew"):
                flow_text = f"In {y} {part}"
            elif part.startswith("its deposits"):
                flow_text = f"In {y} {part}"
            else:
                flow_text = f"In {y} {part}"
            if net_ebitda is not None:
                flow_text += f" ({fmt(net_ebitda, 1)} times EBITDA)"
        elif len(parts) == 2:
            flow_text = f"In {y} {parts[0]} and {parts[1]}"
            if net_ebitda is not None:
                flow_text += f" (on net {fmt(net_ebitda, 1)} times EBITDA)"
        else:
            flow_text = f"In {y} {parts[0]} and {parts[1]}"
            if net_ebitda is not None:
                flow_text += f" (on net {fmt(net_ebitda, 1)} times EBITDA)"
        
        # Check if there's a stated purpose for this year
        purpose = purposes_data.get(y)
        has_purpose = (purpose and purpose.get("value") and 
                      str(purpose["value"]).strip().lower() not in ("none stated", "not_found", ""))
        
        if has_purpose:
            flow_text += "; the company states a purpose (section 3)"
        else:
            # Add year label fact
            if label in ("P", "M"):
                # Calculate usual dividend
                dividends = []
                for k in range(2022, 2026):
                    if k != y:
                        for v in c["values"]:
                            if v.get("var") == "dividends_paid" and v.get("year") == k:
                                div_val = v.get("value")
                                if div_val is not None:
                                    dividends.append(div_val)
                                break
                if dividends:
                    mean_div = sum(dividends) / len(dividends)
                    current_div = None
                    for v in c["values"]:
                        if v.get("var") == "dividends_paid" and v.get("year") == y:
                            current_div = v.get("value")
                            break
                    if current_div is not None and mean_div > 0:
                        multiple = divide(current_div, mean_div)
                        if multiple is not None:
                            multiple_int = int(round(multiple))
                            multiple_words = number_to_words(multiple_int)
                            flow_text += f", in the same year as a dividend {multiple_words} times the usual one"
            elif label in ("I", "M"):
                acquisitions = None
                for v in c["values"]:
                    if v.get("var") == "acquisitions" and v.get("year") == y:
                        acquisitions = v.get("value")
                        break
                if acquisitions is not None and acquisitions > 0:
                    flow_text += ", in the same year as its purchase of another business"
        
        flow_text += "."
        short.append(flow_text)
    
    # SENTENCE 5: Not found
    not_found_items = []
    
    # 5.1: Missing purposes for flows
    for y in [year, year-1]:
        if y < 2022:
            continue
        curr = c["annual"].get(y)
        prev = c["annual"].get(y-1)
        if curr is None or prev is None:
            continue
        label = curr.get("label")
        if label not in ("P", "I", "M", "U"):
            continue
        
        # Calculate changes
        loan_change = (curr.get("S") or 0) - (prev.get("S") or 0)
        dep_change = (curr.get("C") or 0) - (prev.get("C") or 0)
        net_flow = loan_change - dep_change
        
        if net_flow == 0:
            continue
        
        # Check which changes are included
        loan_included = loan_change != 0 and abs(loan_change) >= 0.05 * abs(net_flow)
        dep_included = dep_change != 0 and abs(dep_change) >= 0.05 * abs(net_flow)
        
        # Check if purpose is missing
        purpose = purposes_data.get(y)
        has_purpose = (purpose and purpose.get("value") and 
                      str(purpose["value"]).strip().lower() not in ("none stated", "not_found", ""))
        
        if not has_purpose:
            if loan_included and dep_included:
                not_found_items.append(f"a stated purpose of the rise and the withdrawal in {y}")
            elif loan_included:
                if loan_change > 0:
                    not_found_items.append(f"a stated purpose of the rise in {y}")
                else:
                    not_found_items.append(f"a stated purpose of the fall in {y}")
            elif dep_included:
                if dep_change > 0:
                    not_found_items.append(f"a stated purpose of the rise in {y}")
                else:
                    not_found_items.append(f"a stated purpose of the withdrawal in {y}")
    
    # 5.2-5.6: Other not found items
    # We need to check for missing data according to D-175 spec
    
    # Collect positions with missing data
    missing_interest = []
    missing_early_repay = []
    missing_sale = []
    missing_rate = []
    missing_notice = []
    
    for p in main:
        pid_label = labels.get(p["id"], p["id"])
        if p["direction"] == "loan":
            if p.get("interest") is None:
                missing_interest.append(pid_label)
            if p.get("terms", {}).get("ending_early", {}).get("value") == "NOT_FOUND":
                missing_early_repay.append(pid_label)
            if p.get("terms", {}).get("sale", {}).get("value") == "NOT_FOUND":
                missing_sale.append(pid_label)
            # Check for rate and maturity
            rate_val = p.get("terms", {}).get("rate", {}).get("value")
            mat_val = p.get("terms", {}).get("maturity", {}).get("value")
            rate_nf = not rate_val or str(rate_val).strip().upper() == "NOT_FOUND"
            mat_nf = not mat_val or str(mat_val).strip().upper() == "NOT_FOUND"
            if rate_nf and mat_nf:
                missing_rate.append(pid_label)
            elif rate_nf:
                missing_rate.append(pid_label)
            elif mat_nf:
                # Add maturity separately
                not_found_items.append(f"{pid_label}'s maturity")
        elif p["direction"] == "deposit":
            if p.get("interest") is None:
                missing_interest.append(pid_label)
            if p.get("terms", {}).get("rate", {}).get("value") == "NOT_FOUND":
                missing_rate.append(pid_label)
            if p.get("terms", {}).get("sale", {}).get("value") == "NOT_FOUND":
                missing_sale.append(pid_label)
            # Check for notice/withdrawal
            # D-175: "D1's notice for withdrawing (maturity not found)"
            # So only add if maturity is NOT_FOUND
            maturity = p.get("terms", {}).get("maturity", {}).get("value")
            if maturity is None or str(maturity).strip().upper() == "NOT_FOUND":
                if p.get("terms", {}).get("ending_early", {}).get("value") == "NOT_FOUND":
                    missing_notice.append(pid_label)
    
    # Add not found items in order
    # 5.2: interest on positions
    if missing_interest:
        # Sort to maintain order
        for pid_label in missing_interest:
            not_found_items.append(f"the interest on {pid_label}")
    
    # 5.3: L1's counterparty name and/or country
    if main:
        l1 = [p for p in main if p["direction"] == "loan"]
        if l1:
            l1_pos = l1[0]
            name_val = l1_pos.get("name")
            country_val = l1_pos.get("country")
            # Check if name is effectively not stated: None, NOT_FOUND, or starts with "not named"
            nn = (name_val is None or str(name_val).strip().upper() == "NOT_FOUND" or 
                  (isinstance(name_val, str) and "not named" in name_val.lower()))
            # Check if country is effectively not stated: None, NOT_FOUND, or not a valid country code
            nc = (country_val is None or str(country_val).strip().upper() == "NOT_FOUND" or not code(country_val))
            if nn and nc:
                not_found_items.append("the name and country of L1's group counterparty")
            elif nn:
                not_found_items.append("the name of L1's group counterparty")
            elif nc:
                not_found_items.append("the country of L1's group counterparty")
    
    # 5.4: L1's terms (interest rate and maturity)
    # D-175: "L1's interest rate and maturity (or only the one not found)"
    l1_label = None
    if main:
        l1 = [p for p in main if p["direction"] == "loan"]
        if l1:
            l1_pos = l1[0]
            l1_label = labels.get(l1_pos["id"], l1_pos["id"])
            terms = l1_pos.get("terms") or {}
            rate_val = terms.get("rate", {}).get("value")
            mat_val = terms.get("maturity", {}).get("value")
            rate_nf = not rate_val or str(rate_val).strip().upper() == "NOT_FOUND"
            mat_nf = not mat_val or str(mat_val).strip().upper() == "NOT_FOUND"
            if rate_nf and mat_nf:
                not_found_items.append(f"{l1_label}'s interest rate and maturity")
            elif rate_nf:
                not_found_items.append(f"{l1_label}'s interest rate")
            elif mat_nf:
                not_found_items.append(f"{l1_label}'s maturity")
    
    # 5.3.5: Whether L1 can be repaid early (already handled in missing_early_repay)
    for pid_label in missing_early_repay:
        not_found_items.append(f"whether {pid_label} can be repaid early")
    
    # 5.5: interest rates, notice for other positions
    # But we've already handled L1 above, so only handle other loans
    for pid_label in missing_rate:
        if l1_label and pid_label != l1_label:  # Skip L1 as we handled it above
            not_found_items.append(f"{pid_label}'s interest rate")
        elif not l1_label:
            not_found_items.append(f"{pid_label}'s interest rate")
    for pid_label in missing_notice:
        not_found_items.append(f"{pid_label}'s notice for withdrawing")
    
    # 5.6: what happens on sale
    parent_name = c.get("parent") or "the parent"
    if len(missing_sale) == 1:
        not_found_items.append(f"what happens to {missing_sale[0]} if {parent_name} sells its stake")
    elif len(missing_sale) > 1:
        # Combine: "what happens to L1 and D1 if ..."
        combined = ", ".join(missing_sale[:-1]) + " and " + missing_sale[-1]
        not_found_items.append(f"what happens to {combined} if {parent_name} sells its stake")
    
    if not_found_items:
        short.append("Not found in the annual reports 2022–2025 and the company's announcements: " + "; ".join(not_found_items) + ".")
    else:
        short.append("Nothing searched for was missing from the annual reports 2022–2025 and the company's announcements.")
    
    return short
