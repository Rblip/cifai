"""D-186: markers for information that is missing and must be corrected (draft version only).

A value is marked where its explanation (trace) points to a workbook input that is
1. empty ("not entered"), always; or
2. NOT_FOUND although, by logic, it must exist: every loan or deposit the report shows has a counterparty, a country,
   an amount at each year-end, interest for the year (possibly zero), an interest rate or a rule for it, and a
   maturity or notice; every listed company reports earnings per share, net income, dividends, cash, borrowings,
   interest income and expense, current tax, and has a parent's stake.
Items that may not exist (a stated purpose, a clause on sale or early repayment, the lender's own accounts, a
country-by-country report) are not marked when NOT_FOUND. The published version shows no markers.
"""

MARK = "●"

MUST_EXIST_VALUES = {"eps", "net_income", "dividends_paid", "buybacks", "capex", "cash_end", "debt_external",
                     "pos_end", "int_group", "int_income_total", "int_expense_total", "cur_tax", "stake"}
MUST_EXIST_TERMS = {"rate", "maturity"}
MUST_EXIST_POSITIONS = {"country", "counterparty", "name"}
NO_FLAG = {"method", "available", "not_applicable", "old_template", "unresolved", "unselected", "missing_source"}


def _empty(value):
    return value is None or str(value).strip() == ""


def cause_flag(cause, companies):
    """True if this cause is an input students must correct."""
    category = cause.get("category")
    if category in ("not_entered", "conflict"):
        return True
    if category in NO_FLAG:
        return False
    c = companies.get(cause.get("company"))
    if c is None:
        return False
    sheet, field, pid = cause.get("sheet"), cause.get("field"), cause.get("position")
    if sheet == "Values":
        item = "C1" if str(field).startswith("cp_") else pid
        record = next((v for v in c.get("values", []) if v.get("var") == field and v.get("item") == item
                       and (cause.get("year") is None or v.get("year") == cause.get("year"))), None)
        if record is None:
            # No workbook row behind this field (an engine-derived input): an empty must-exist row counts
            return field in MUST_EXIST_VALUES and category is None
        printed = record.get("printed")
        if _empty(printed):
            return True
        return printed == "NOT_FOUND" and field in MUST_EXIST_VALUES
    position = next((p for p in c.get("positions", []) if p.get("id") == pid), None)
    if sheet == "Terms" and position is not None:
        value = (position.get("terms", {}).get(field) or {}).get("value")
        if _empty(value):
            return True
        return str(value).upper() == "NOT_FOUND" and field in MUST_EXIST_TERMS
    if sheet == "Positions" and position is not None and field in MUST_EXIST_POSITIONS:
        key = "name" if field in ("counterparty", "name") else field
        return _empty(position.get(key)) or not position.get("named", True) and key == "name"
    return False


def _walk(value, companies, found):
    if isinstance(value, dict):
        causes = value.get("causes") or []
        text = str(value.get("text") or value.get("value") or "")
        if "not entered" in text or any(cause_flag(x, companies) for x in causes if isinstance(x, dict)):
            if value.get("reason") or causes or "not entered" in text:
                value["flag"] = True
                found.append(value)
        for k, v in value.items():
            if k not in ("causes", "flag"):
                _walk(v, companies, found)
    elif isinstance(value, list):
        for v in value:
            _walk(v, companies, found)


def mark_documents(documents, companies):
    """Set flag=True on every traced value that students must correct; return the number of flags per document."""
    by_name = {c["name"]: c for c in companies}
    counts = {}
    for doc in documents:
        found = []
        for key in ("metrics", "intro", "sections", "supplements"):
            _walk(doc.get(key), by_name, found)
        # A table can appear twice in a document (as a block and in the section's tables): count distinct values
        import json
        distinct = {json.dumps([v.get("text"), v.get("value"), v.get("causes")], sort_keys=True, default=str) for v in found}
        doc["flags"] = len(distinct)
        counts[doc.get("id")] = len(distinct)
    return counts
