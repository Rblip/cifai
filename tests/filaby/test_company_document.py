"""Company documents: the rules of decisions D-152 to D-155 and the reference documents.

Targets are taken from the reference company documents (reference/company_documents/*.tex, the
worked example, Appendices A1 to A4). Source citations use the workbook's own source IDs and
pages (for example "EL_AR_2025, p. 66"), not the reference's "AR 2025, note 18".
"""
import re

import pytest

from conftest import (cell_text, doc_text, intro_paragraph, norm, paragraph, rows, section, tables)

SPAIN = ["Example S.A.", "Ejemplo Envases S.A.", "Ejemplo Logística S.A."]
IDS = ["example", "envases", "logistica"]


def in_short(doc):
    return intro_paragraph(doc, "In short")


def section1_labels(doc):
    labels = [r[0] for r in rows(tables(section(doc, "1 "))[0])]
    return [re.sub(r" \(banks, bonds\)", "", l) for l in labels]


# ------------------------------------------------------------------ whole document

@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_about_this_document(spain, name):
    text = norm(doc_text(spain.doc(name)))
    assert ("Section 1 reports the company's own figures beside its largest loan from and its largest deposit "
            "with a group counterparty; section 2, the break-even stake test for the largest loan from abroad (or "
            "the largest loan, if none is from abroad); section 3, the terms "
            "and sources of both; section 4, any information the company wants to add; the appendix, the other "
            "loans and deposits and the company figures used, with their sources.") in text


@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_no_usable_or_doubtful(spain, name):
    """D-154: 'saves tax' / 'may not save tax'; never 'usable' or 'doubtful' in published text."""
    text = doc_text(spain.doc(name)).lower()
    assert "usable" not in text and "doubtful" not in text


@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_no_amount_in_millions_with_three_decimals(spain, name):
    """Estimates in millions: one decimal ("EUR 7.6 million"); reported amounts as printed ("EUR 30.25 million")."""
    text = doc_text(spain.doc(name))
    assert not re.search(r"\d\.\d{3,} million", text), re.findall(r"[\d,]+\.\d{3,} million", text)


@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_no_purpose_year_prefix_or_none_stated(spain, name):
    text = doc_text(spain.doc(name))
    assert "Purpose in 20" not in text and "none stated" not in text.lower()


@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_no_unavailable(spain, name):
    """Point 5: a gap is 'not found' (the team searched) or 'n.a.'; never 'Unavailable'."""
    assert "Unavailable" not in doc_text(spain.doc(name))


# ------------------------------------------------------------------ In short

def test_in_short_not_found_example_sa(spain):
    assert in_short(spain.doc("Example S.A.")).endswith(
        "Not found in the annual reports 2022–2025 and the company's announcements: a stated purpose of the "
        "rise in 2025; whether L1 can be repaid early; what happens to L1 if Example Holding SE sells its stake.")


def test_in_short_logistica_purpose_is_found(spain):
    text = in_short(spain.doc("Ejemplo Logística S.A."))
    assert "Not found in" in text and "whether L1 can be repaid early" in text
    assert "a stated purpose of" not in text   # D-175: the purpose is stated; In short points to section 3


def test_in_short_tax_logistica_one_decimal(spain):
    assert "EUR 7.6 million" in in_short(spain.doc("Ejemplo Logística S.A."))


# ------------------------------------------------------------------ Section 1

S1 = {
    "Example S.A.": ["Earnings per share (basic)", "Share price, 31 December 2025", "of which value from growth",
                     "Borrowings outside the group, end of 2025", "Group loans owed (L1), end of 2025",
                     "Interest on L1, a year", "Corporate income tax saved by deducting that interest, a year",
                     "Dividends paid"],
    "Ejemplo Logística S.A.": ["Earnings per share (basic)", "Share price, 31 December 2025",
                               "of which value from growth", "Borrowings outside the group, end of 2025",
                               "Group loans owed, end of 2025", "of which L1, the largest",
                               "Interest on group loans, a year",
                               "Corporate income tax saved by deducting that interest, a year", "Dividends paid"],
    "Ejemplo Envases S.A.": ["Earnings per share (basic)", "Share price, 31 December 2025",
                             "of which value from growth", "Borrowings outside the group, end of 2025",
                             "Group loans owed (L1), end of 2025", "Interest on L1, a year",
                             "Corporate income tax saved by deducting that interest, a year",
                             "Deposits with group counterparties (D1), end of 2025", "Interest earned on D1, a year",
                             "Corporate income tax on that interest, a year", "Dividends paid"],
}


@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_section1_rows(spain, name):
    """D-152: a total row and 'of which L1, the largest' only if there is more than one group loan."""
    assert section1_labels(spain.doc(name)) == S1[name]


@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_section1_no_duplicate_rows(spain, name):
    labels = section1_labels(spain.doc(name))
    assert len(labels) == len(set(labels)), labels


@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_section1_per_euro_note(spain, name):
    assert "Per euro of earnings: the amount per share divided by earnings per share (EPS)." in \
        doc_text(spain.doc(name))


def test_section1_per_euro_values_example_sa(spain):
    r = {row[0]: row for row in rows(tables(section(spain.doc("Example S.A."), "1 "))[0])}
    assert r["Earnings per share (basic)"][1:3] == ["EUR 1.30", "1.00"]
    assert r["Group loans owed (L1), end of 2025"][1:3] == ["EUR 6.62", "5.1"]


# ------------------------------------------------------------------ Section 2

@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_section2_tests_only_l1(spain, name):
    """D-152: the break-even stake test covers the largest loan (C1) only."""
    ids = [r[0] for r in rows(tables(section(spain.doc(name), "2 "))[0])]
    assert ids == ["L1"]


def test_section2_note_names_untested_loan(spain):
    text = norm(doc_text(spain.doc("Ejemplo Logística S.A.")))
    assert "The test covers the largest loan; the other group loan, L2, is listed in the appendix." in text


def test_section2_example_sa_result(spain):
    row = rows(tables(section(spain.doc("Example S.A."), "2 "))[0])[0]
    assert row[1:] == ["70%", "25", "6", "24%", "Yes"] or row[1:] == ["70%", "25", "6", "24%", "yes"]


# ------------------------------------------------------------------ Section 3

@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_section3_title_and_columns(spain, name):
    sec = section(spain.doc(name), "3 ")
    assert sec["heading"] == "3 The largest loan and deposit, and sources"
    assert "Other terms" in [cell_text(h) for h in tables(sec)[0]["headers"]]
    assert "Other terms: whether the position can be repaid early, and what happens to it if the " \
           "company is sold." in doc_text(spain.doc(name))


@pytest.mark.parametrize("name,ids", [("Example S.A.", ["L1"]), ("Ejemplo Envases S.A.", ["L1", "D1"]),
                                      ("Ejemplo Logística S.A.", ["L1"])], ids=IDS)
def test_section3_main_positions(spain, name, ids):
    assert [r[0] for r in rows(tables(section(spain.doc(name), "3 "))[0])] == ids


def test_purpose_example_sa(spain):
    """Reference wording; the year sentences follow from the year labels (P in 2025, I in 2023)."""
    text = norm(paragraph(section(spain.doc("Example S.A."), "3 "), "Purpose stated by the company."))
    assert text == ("Purpose stated by the company. None found. In the same year as the rise of 2025, the company "
                    "paid a dividend four times the usual one; in the same year as the rise of 2023, it bought "
                    "another business.")


def test_purpose_logistica(spain):
    text = norm(paragraph(section(spain.doc("Ejemplo Logística S.A."), "3 "), "Purpose stated by the company."))
    assert text == ('Purpose stated by the company. The increase of L1 in 2025, EUR 50 million: "to finance the '
                    'purchase of warehouses near Valencia" (AR 2025, p. 66).')   # D-187: sources as readers know them


def test_maturity_example_sa(spain):
    text = norm(paragraph(section(spain.doc("Example S.A."), "3 "), "Maturity and other terms."))
    assert text.endswith("Not found: whether it can be repaid early, and what happens to it if Example Holding SE "
                         "sells its stake.")


# ------------------------------------------------------------------ Appendix

def test_appendix_other_loans_logistica(spain):
    sec = section(spain.doc("Ejemplo Logística S.A."), "Appendix")
    assert sec["heading"] == "Appendix Other loans and deposits"
    t = tables(sec)[0]
    assert [cell_text(h) for h in t["headers"]] == ["ID", "Group counterparty (country)", "Amount, end of 2025",
                                                     "Per share", "Per euro of earnings", "Interest rate, a year",
                                                     "Source"]
    row = rows(t)[0]
    assert row[0] == "L2" and row[3] == "EUR 0.75" and row[4] == "2.1"


@pytest.mark.parametrize("name", SPAIN, ids=IDS)
def test_appendix_deduction_row(spain, name):
    """D-154: one row, 'yes: the company pays corporate income tax, ... below the legal cap (30% of EBITDA)'."""
    figures = [t for t in tables(section(spain.doc(name), "Appendix")) if cell_text(t["headers"][0]) == "Company figures"][0]
    hits = [r for r in rows(figures) if r[0] == "Does deducting the interest save tax in 2025?"]
    assert len(hits) == 1
    assert hits[0][1].startswith("yes: the company pays corporate income tax")
    assert "below the legal cap (30% of EBITDA)" in hits[0][1]
    assert not [r for r in rows(figures) if r[0].startswith("Interest deductible in")]


# ------------------------------------------------------------------ EPS <= 0 and the validity screen

def test_loss_per_euro_na(loss):
    doc = next(iter(loss.docs.values()))
    for row in rows(tables(section(doc, "1 "))[0]):
        if row[0] != "of which value from growth":
            assert row[2] == "n.a. (loss)", row


def test_loss_validity_sentence(loss):
    """D-153, sentence 3: the row shows n.a. and the sentence as its basis."""
    doc = next(iter(loss.docs.values()))
    row = [r for r in rows(tables(section(doc, "1 "))[0]) if r[0] == "of which value from growth"][0]
    assert row[3] == ("n.a.: 2025 net income was unusually low (below half the 2022–2024 average); the share price "
                      "may reflect an expected recovery, not value from growth")
    assert row[1] == "n.a." and row[2] == "n.a."


def test_loss_growth_results_empty(loss):
    c = next(iter(loss.companies.values()))
    for code in ("A7", "B7", "B8", "C3"):
        assert c["results"].get(code) is None, code


# ------------------------------------------------------------------ v0.62 workbook

def test_v062_single_loan_rows(sa062):
    """Example S.A. in v0.62 has one group loan: no total row, no 'of which L1'."""
    labels = section1_labels(next(iter(sa062.docs.values())))
    assert "Group loans owed (L1), end of 2025" in labels
    assert "Group loans owed, end of 2025" not in labels and "Interest on group loans, a year" not in labels


# ------------------------------------------------------------------ D-158: C1's loan is not L1

def test_section2_covers_c1_when_largest_loan_is_domestic(largest_domestic):
    doc = next(iter(largest_domestic.docs.values()))
    assert [r[0] for r in rows(tables(section(doc, "2 "))[0])] == ["L2"]


def test_section2_note_when_c1_is_not_l1(largest_domestic):
    doc = next(iter(largest_domestic.docs.values()))
    assert ("The test covers the largest loan from abroad, L2; the other group loan, L1, is not tested."
            in norm(doc_text(doc)))


# ------------------------------------------------------------------ D-157: lender's country not stated

def test_country_not_stated_in_short(country_not_stated):
    doc = next(iter(country_not_stated.docs.values()))
    assert "the name and country of L1's group counterparty" in in_short(doc)


def test_country_not_stated_section2_not_known(country_not_stated):
    doc = next(iter(country_not_stated.docs.values()))
    row = rows(tables(section(doc, "2 "))[0])[0]
    assert row[0] == "L1" and row[-1].lower() == "not known"
