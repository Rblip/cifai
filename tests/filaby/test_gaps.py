"""D-159 and D-160: interest from a stated rate, and how the pages state gaps.

No page shows "Unavailable". Each gap says why: "not found", "not known", "n.a." or "held for review".
Positions that no longer exist at the end of 2025 are not listed. A total that includes a figure not known
is "not known". Where no loan is known to come from abroad, that block is one row, "none known".
"""
import re

import pytest

from conftest import doc_text, rows, section, tables

RUNS = ["spain", "sa062", "lender_combined", "country_not_stated", "largest_domestic", "loss", "c1_not_named",
        "c1_smaller", "rate_before_swaps", "cns_rate", "deposits_gaps"]


def first(run):
    return next(iter(run.docs.values()))


def section1(doc):
    return {r[0]: r for r in rows(tables(section(doc, "1 "))[0])}


def country_rows(run, page_id="country-es"):
    return [r for t in tables(section(run.doc(page_id), "1 ")) for r in rows(t)]


@pytest.mark.parametrize("fixture", RUNS)
@pytest.mark.parametrize("kind", ["company", "country", "overview"])
def test_no_unavailable(request, fixture, kind):
    run = request.getfixturevalue(fixture)
    bad = {d.get("name") or d["id"]: doc_text(d).count("Unavailable")
           for d in run.bundle["documents"] if d["kind"] == kind}
    assert {k: v for k, v in bad.items() if v} == {}


@pytest.mark.parametrize("fixture", RUNS)
def test_no_placeholder_in_amounts(request, fixture):
    run = request.getfixturevalue(fixture)
    for d in run.bundle["documents"]:
        text = doc_text(d)
        assert not re.search(r"(EUR|PLN) (Unavailable|None|nan)", text), d.get("name") or d["id"]
        assert "| None |" not in text and not re.search(r"\| None$", text, re.M), d.get("name") or d["id"]


# ------------------------------------------------------------------ D-159: interest from a stated rate

def test_rate_before_swaps_interest_estimated(rate_before_swaps):
    s1 = section1(first(rate_before_swaps))
    row = s1["Interest on L1, a year"]
    assert row[1] == "EUR 0.22" and re.search(r"\b4(\.0)?%", row[3]) and "estimated" in row[3].lower()
    assert s1["Corporate income tax saved by deducting that interest, a year"][1] == "EUR 0.05"


def test_country_not_stated_company_and_country_agree(cns_rate):
    row = section1(first(cns_rate))["Corporate income tax saved by deducting that interest, a year"]
    assert row[1] == "EUR 0.05" and "18.5 million" in row[3]
    r = country_rows(cns_rate)
    i = next(k for k, x in enumerate(r) if x[0].startswith("Loans from group counterparties, country not stated"))
    assert r[i + 1][1:3] == ["-18.5", "-12.6%"]


# ------------------------------------------------------------------ D-160: blocks and gaps on the country page

def test_none_known_stands_alone(cns_rate):
    """No loan from abroad: the abroad block is one row; the next row starts the next block."""
    r = country_rows(cns_rate)
    i = next(k for k, x in enumerate(r) if x[0] == "Loans from group counterparties abroad")
    assert r[i][1] == "none known"
    assert r[i + 1][0].startswith("Loans from group counterparties, country not stated")
    assert r[i + 1][0] == "Loans from group counterparties, country not stated"   # no "(1 company)" (D-165)


def test_no_deposit_block_figures_without_deposits(cns_rate):
    """No deposits with group counterparties abroad: one row "n.a." (v0.7, section 8.2), no zero totals, no 'None' country."""
    r = country_rows(cns_rate)
    dep = [x for x in r if x[0].startswith("Deposits with group counterparties abroad")]
    if dep:
        i = r.index(dep[0])
        assert dep[0][1] == "n.a." and (i + 1 == len(r) or not r[i + 1][0].startswith("Countries"))


def test_deposit_without_interest_is_not_known(deposits_gaps):
    """D-171: a block whose tax change is not known is one row with the reason; no countries row, no base."""
    r = country_rows(deposits_gaps)
    i = next(k for k, x in enumerate(r) if x[0].startswith("Deposits with group counterparties abroad"))
    assert r[i][0] == "Deposits with group counterparties abroad" and r[i][1:] == ["", ""]
    assert r[i + 1] == ["Tax change in Spain and abroad", "not known", "the interest is not reported"]
    assert len(r) == i + 2


def test_block_not_known_company_not_named(deposits_gaps):
    """D-171: the note names a company only where a tax change is computed for it; otherwise 'one company'."""
    from conftest import norm
    t = norm(doc_text(deposits_gaps.doc("country-es")))
    assert re.search(r"[Tt]he deposit abroad: one company, EUR [\d.,]+ million; the interest is not reported\.", t)   # D-189: capital at a sentence start
    assert not re.search(r"the deposits? abroad: Example S\.A\.", t)


# ------------------------------------------------------------------ D-160: positions that no longer exist

def test_ended_position_not_listed(deposits_gaps):
    doc = first(deposits_gaps)
    assert [r[0] for r in rows(tables(section(doc, "3 "))[0])] == ["L1", "D1"]
    ids = [r[0] for t in tables(section(doc, "Appendix")) for r in rows(t)]
    assert not [i for i in ids if re.fullmatch(r"[LD]\d", i)], ids


def test_section1_rows_with_one_deposit(deposits_gaps):
    s1 = section1(first(deposits_gaps))
    labels = [re.sub(r" \(banks, bonds\)", "", l) for l in s1]
    assert labels == ["Earnings per share (basic)", "Share price, 31 December 2025", "of which value from growth",
                      "Borrowings outside the group, end of 2025", "Group loans owed (L1), end of 2025",
                      "Interest on L1, a year", "Corporate income tax saved by deducting that interest, a year",
                      "Deposits with group counterparties (D1), end of 2025", "Interest earned on D1, a year",
                      "Corporate income tax on that interest, a year", "Dividends paid"]
    assert s1["Deposits with group counterparties (D1), end of 2025"][1] == "EUR 0.35"
    assert s1["Interest earned on D1, a year"][1] == "not found"
    assert s1["Corporate income tax on that interest, a year"][1] == "not known"
