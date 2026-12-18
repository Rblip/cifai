"""Fixed wording of the method specification v0.7, section "Fixed wording", not covered by the other tests,
and D-163 (country page: funding row over loans from abroad or from a country not stated; one line on domestic loans).
"""
import re

import pytest

from conftest import FIXTURES, cell_text, doc_text, rows, run_of, section, tables

SPAIN = ["Example S.A.", "Ejemplo Envases S.A.", "Ejemplo Logística S.A."]
IDS = ["example", "envases", "logistica"]
OPENING = ("FiLaby is a CIFAI project at Humboldt-Universität zu Berlin in which teams of students assess, from "
           "published reports, the loans and deposits between listed companies and the other companies of their "
           "multinational groups.")
NOT_JUDGE = ("The assessment does not judge whether interest rates within the group are fair; it assesses the "
             "transparency of the intra-group loans and deposits.")


def norm(s):
    return re.sub(r"\s+", " ", s.replace("–", "-").replace("’", "'")).strip()


def fx(name):
    return run_of(name, [FIXTURES / f"FiLaby_workbook_v0.62_ExampleSA_{name}.xlsx"])


def first(run):
    return next(iter(run.docs.values()))


def s1_row(doc, label):
    return next(r for r in rows(tables(section(doc, "1 "))[0]) if r[0] == label)


# ------------------------------------------------------------------ all pages

@pytest.mark.parametrize("name", SPAIN + ["country-es"], ids=IDS + ["country"])
def test_opening_sentence(spain, name):
    assert norm(OPENING) in norm(doc_text(spain.doc(name)))


@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_does_not_judge(spain, name):
    assert norm(NOT_JUDGE) in norm(doc_text(spain.doc(name)))


# ------------------------------------------------------------------ company document

@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_deduction_answer(spain, name):
    t = norm(doc_text(spain.doc(name)))
    assert re.search(r"Does deducting the interest save tax in 2025\? \| yes: the company pays corporate income tax"
                     r"( \(EUR [\d.,]+ million for 2025\))?, and its (net )?interest is below the legal cap "
                     r"\(30% of EBITDA\)", t)


def test_validity_screen_domination():
    r = s1_row(first(fx("domination")), "of which value from growth")
    assert r[3] == ("n.a.: a domination agreement with Example Holding SE sets what the other shareholders receive; "
                    "the price follows the agreement, not the company's growth")


def test_validity_screen_no_growth_value():
    r = s1_row(first(fx("no_growth_value")), "of which value from growth")
    assert r[3] == "n.a.: at our estimated cost of equity of 7.75%, the share price contains no value from growth"


def test_break_even_above_100():
    r = rows(tables(section(first(fx("break_even_above_100")), "2 "))[0])[0]
    assert r[4] == "above 100% (not reached at any stake)" and r[5] == "No"


def test_other_loans_plural():
    t = norm(doc_text(first(fx("three_loans"))))
    assert "The test covers the largest loan; the other group loans, L2 and L3, are listed in the appendix." in t


# ------------------------------------------------------------------ country page

def test_country_rows(spain):
    labels = [r[0] for t in tables(section(spain.doc("country-es"), "1 ")) for r in rows(t)]
    """D-169, D-172: the new labels; the old ones are gone."""
    for l in ("Tax saving in Spain: the interest is deducted from taxable profit",
              "Tax on the interest abroad", "Net change in tax collected, all countries",
              "Tax on the interest earned, in Spain", "Tax saving abroad: the group counterparty deducts the same interest"):
        assert l in labels, l
    assert not [l for l in labels if l.startswith(("Tax reduced", "Tax collected", "Net effect"))]


def funding_row(spain):
    return next(r for s in spain.doc("country-es")["sections"] for t in tables(s) for r in rows(t)
                if r[0].startswith("Group counterparty's funding and tax"))


def test_d163_funding_row(spain):
    """D-163: over the loans from abroad and from a country not stated; Logística's domestic L2 is not in this row.
    D-171: the one loan not found (Logística's L1) has a lender that is not named, which the row above already
    says, so 'Where not found' is a dash."""
    r = funding_row(spain)
    assert r[0] == "Group counterparty's funding and tax (loans from abroad or from a country not stated)"
    assert r[3] == "2 of 3"
    assert r[4] == "—"


def test_d163_domestic_line(spain):
    t = norm(doc_text(spain.doc("country-es")))
    """D-163, D-171, D-172: the tax saving is computed for Spain's domestic loan, so the tax-group clause stays;
    no "tax group: see note"."""
    assert re.search(r"Loans from group counterparties in Spain: 1 company, EUR [\d.,]+ million owed; the interest is "
                     r"taxed in Spain \(tax saving EUR [\d.,]+ million; within a tax group, no tax is saved\)\.", t)
    assert "see note" not in t


@pytest.mark.parametrize("fixture", ["spain", "country_not_stated"])
def test_d165_block_headings_without_count(request, fixture):
    """D-165: section 1 block headings carry no "(n companies)"; the note names the companies."""
    run = request.getfixturevalue(fixture)
    page = next(d for d in run.bundle["documents"] if d["kind"] == "country")
    heads = [r[0] for t in tables(section(page, "1 ")) for r in rows(t)
             if r[0].startswith(("Loans from group counterparties", "Deposits with group counterparties"))]
    assert heads and not [h for h in heads if "compan" in h]
