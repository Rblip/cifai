"""Update 9: country page fixes (group 36: D-170, D-172, section 3 counts) and overview page 1 (group 37: D-179)."""
import json

import pytest

from conftest import doc_text, norm, rows, section, tables

OPENING = ("FiLaby is a CIFAI project at Humboldt-Universität zu Berlin in which teams of students assess, from "
           "published reports, the loans and deposits between listed companies and the other companies of their "
           "multinational groups.")


def overview(run):
    return next(d for d in run.bundle["documents"] if d["kind"] == "overview")


# ------------------------------------------------------------------ group 36: country page

def s1(spain):
    return rows(tables(section(spain.doc("country-es"), "1 "))[0])


def test_net_change_percent_is_a_range(spain):
    """D-170: a range of amounts gives a range of percentages, never its midpoint."""
    r = s1(spain)
    i = next(k for k, x in enumerate(r) if x[0] == "Loans from group counterparties abroad")
    net = next(x for x in r[i:] if x[0] == "Net change in tax collected, all countries")
    assert net[1:] == ["-20.2 to -13.9", "-10.2% to -7.0%"]


def test_no_old_terms_anywhere_on_the_country_page(spain):
    """D-172 everywhere, header cards included."""
    t = json.dumps(spain.doc("country-es"), ensure_ascii=False)
    for old in ("Tax saved at home", "Tax collected abroad", "Tax reduced", "Tax collected"):
        assert old not in t, old


def test_header_cards_use_the_new_terms(spain):
    t = json.dumps(spain.doc("country-es"), ensure_ascii=False)
    assert "Tax saving at home" in t and "Tax on the interest abroad" in t


SECTION3_LOANS = {
    "Amount owed, each year": "4 of 4",
    "Interest for the year": "2 of 4 (+2 partly)",
    "Group counterparty named": "3 of 4",
    "Its country": "4 of 4",
    "Interest rate, or how it is set": "3 of 4",
    "Maturity": "3 of 4",
    "Whether it can be repaid early; what happens if the company is sold": "1 of 4",   # D-173 amended 13 Dec
}


@pytest.mark.parametrize("label", list(SECTION3_LOANS))
def test_section3_counts_all_group_loans(spain, label):
    """Section 3 counts every group loan existing at the end of 2025 (one per company and group counterparty):
    Spain has 4 (Ejemplo Logística's domestic L2 included), not only each company's largest."""
    t = tables(section(spain.doc("country-es"), "3 "))[0]
    found = {r[0]: r[3] for r in rows(t)}
    assert found[label] == SECTION3_LOANS[label]


# ------------------------------------------------------------------ group 37: overview page 1

ABOUT = ("It summarizes the country pages. Assessed were 3 listed companies in Spain, each controlled by a parent "
         "company heading a multinational group; each company was invited to comment before publication. A group loan "
         "is money a company owes to another company of its group; a deposit is cash it places with one, e.g. in a "
         "cash pool. The group counterparty is the company of the same group on the other side. We analysed 4 group "
         "loans and 1 deposit existing at the end of 2025; several loans with the same group counterparty count as "
         "one. In brackets: the number of loans or deposits behind a figure.")

FINDINGS = [
    ("1 of 5", "loans and deposits: the reports state whether it can be repaid early or what happens to it if the "
               "company is sold (5)."),   # D-173 amended 13 Dec
    ("2 of 3", "loans from abroad or from a country not stated: the reports found state how the lender is funded, "
               "which affects the tax it pays on the interest (3)."),
    ("3 of 5", "loans and deposits: the interest for the year is reported for the position itself (5)."),
]

WHO = [["named", "4 of 5 (5)"], ["its country stated", "5 of 5 (5)"],
       ["its funding and tax published (loans from abroad or from a country not stated)", "2 of 3 (3)"]]

GAPS = [["1. Whether the position can be repaid early, or what happens to it if the company is sold", "4 of 5 (5)"],   # D-173 amended
        ["2. The interest for the year on the position itself", "2 of 5 (5)"],
        ["3. The interest rate, or how it is set", "1 of 5 (5)"],
        ["4. Maturity, or notice for withdrawing", "1 of 5 (5)"]]


def test_overview_sections(spain):
    heads = [s["heading"] for s in overview(spain)["sections"]]
    assert heads[:4] == ["Key findings", "1 Who is on the other side?",
                         "2 What the reports do not state about the loans and deposits",
                         "3 Tax: how much of the borrowing company must the group own?"]
    assert not [h for h in heads if h in ("In short", "Scope and method") or h.startswith("1 Transparency")]


def test_overview_opening_and_about(spain):
    t = norm(doc_text(overview(spain)))
    assert norm(OPENING) in t and norm(ABOUT) in t


def test_key_findings(spain):
    blocks = [b for b in section(overview(spain), "Key findings")["blocks"] if b.get("type") == "finding"]
    assert [(b["figure"], b["text"]) for b in blocks] == FINDINGS


def test_who_is_on_the_other_side(spain):
    t = tables(section(overview(spain), "1 Who"))[0]
    assert [str(h) if not isinstance(h, dict) else h.get("text") for h in t["headers"]] == ["The group counterparty",
                                                                                            "Spain"]
    assert rows(t) == WHO


def test_what_the_reports_do_not_state(spain):
    sec = section(overview(spain), "2 What")
    t = tables(sec)[0]
    assert [str(h) if not isinstance(h, dict) else h.get("text") for h in t["headers"]] == ["", "Not stated for"]
    assert rows(t) == GAPS
    text = norm(doc_text(overview(spain)))
    assert "The items not stated most often, loans and deposits together, ranked by how often they occur:" in text
    assert "For 1 of the 2 group loans that rose in 2025, no purpose is stated (2)." in text
    assert ("Reports searched: annual reports, single-entity accounts and announcements of the companies, and the "
            "published accounts of the group counterparties. Counted over loans and deposits existing at the end of "
            "2025.") in text
