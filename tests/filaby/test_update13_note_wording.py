"""Tests update 13 (D-185): fixed wording of the note under section 1 of the country page and of the company cards."""
import re

import pytest

from conftest import norm


def country(run):
    return next(d for d in run.bundle["documents"] if d["kind"] == "country")


def note(run):
    sec = country(run)["sections"][0]
    return norm(" ".join(str(b.get("text", "")) for b in sec["blocks"] if b.get("type") == "note"))


SPAIN_NOTE = (
    "Loans from group counterparties abroad: 3 companies; lenders in France, the Netherlands, the United States; "
    "interest for 2025 EUR 112.5 million. Deposits with group counterparties abroad: 1 company; in France; interest for "
    "2025 EUR 12.0 million. Loans from group counterparties in Spain: 1 company, EUR 150.0 million owed; the interest is "
    "taxed in Spain (tax saving EUR 1.3 million; within a tax group, no tax is saved). Percentages: of the corporate "
    "income tax paid for 2025 by the companies concerned, including subsidiaries taxed with them: the three companies "
    "EUR 198 million; Ejemplo Envases S.A. EUR 28 million. Ejemplo Envases S.A., L1 (France): the lender pays 25.8 on "
    "100 of interest; from its accounts: funded with its own capital. Ejemplo Envases S.A., D1 (France): the group "
    "company is assumed to deduct the interest at the statutory rate of 25.8%. Ejemplo Logística S.A., L1 (the United "
    "States): the lender pays between 0 and 25 on 100 of interest; its accounts are not published; interest estimated "
    "as the reported joint interest less that of the other positions. Example S.A., L1 (the Netherlands): the lender "
    "pays 6 on 100 of interest; from its accounts: 30% own capital, 70% borrowed money. Amounts are rounded; the net is "
    "the sum of the rounded amounts. Not included: withholding tax on interest paid abroad, and restrictions on deducting "
    "interest on group debt. The group gets only its share of the tax saving, but bears all the tax on the interest.")   # D-189


def test_spain_note_in_full(spain):
    assert note(spain) == norm(SPAIN_NOTE)


@pytest.mark.parametrize("phrase", [
    "Positions excluded from the tax table", "displayed net", "unrounded amounts", "unavailable",
    "booking entity", "Missing or unsuitable", "conditional borrower-side", "need review", "D-1",
    "The table gives the effects for identified cross-border group positions",
])
@pytest.mark.parametrize("fixture", ["spain", "germany_ranges", "germany_gaps", "country_not_stated", "deposits_gaps",
                                     "rate_before_swaps", "cns_rate", "lender_combined"])
def test_no_engine_sentences(request, fixture, phrase):
    doc = country(request.getfixturevalue(fixture))
    text = norm(" ".join(str(b.get("text", "")) for s in doc["sections"] for b in s["blocks"]))
    assert phrase not in text


def test_not_in_totals_line(deposits_gaps, country_not_stated):
    assert ("Not in the totals: Example S.A. (invented), D1: interest not found; Example S.A. (invented), D2: interest "
            "not entered.") in note(deposits_gaps)
    assert "Not in the totals: Example S.A. (invented), L1: the counterparty's country not stated." in note(country_not_stated)


def test_no_takeaways_without_result(spain):
    sec = country(spain)["sections"][0]
    assert not any(str(b.get("text", "")).startswith("Take-aways.") for b in sec["blocks"])


def test_company_cards_partial(germany_gaps):
    doc = next(d for d in germany_gaps.bundle["documents"] if d["kind"] == "company")
    card = next(m for m in doc["metrics"] if m["label"] == "Estimated borrower tax saving")
    assert card["qualifier"] == "1 of 2 loans; L2: interest not entered"
