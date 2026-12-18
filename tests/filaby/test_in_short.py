"""D-175: the "In short" paragraph of the company document, sentence by sentence (method specification v0.7,
amended 12 December, section "Company document" and "Fixed wording"). Compared after collapsing whitespace and
unifying quotes and dashes (conftest.norm). The expected Spain texts are those of the reference documents in
reference_v072/.
"""
import pytest

from conftest import FIXTURES, intro_paragraph, norm, run_of

SPAIN = {
    "Example S.A.": "In short: the company borrows from its group. It owes its group EUR 6.62 per share, 5.1 times its earnings per share. We estimate that deducting the interest saves it about EUR 18.5 million of corporate income tax a year, about 4% of its net income. Its group loans rose by EUR 800 million in 2025 (0.8 times EBITDA), in the same year as a dividend four times the usual one. Not found in the annual reports 2022–2025 and the company's announcements: a stated purpose of the rise in 2025; whether L1 can be repaid early; what happens to L1 if Example Holding SE sells its stake.",
    "Ejemplo Envases S.A.": "In short: the company both borrows from its group and deposits cash with it. It owes its group EUR 2.00 per share, 3.3 times its earnings per share, and has deposits of EUR 2.67 per share with the group, 4.4 times. On net, the group owes the company EUR 0.67 per share. We estimate that deducting the interest on L1 saves it about EUR 3.4 million of corporate income tax a year, about 4% of its net income; the interest earned on D1 adds about EUR 3.0 million of tax, about 3% of its net income. Not found in the annual reports 2022–2025 and the company's announcements: whether L1 can be repaid early; what happens to D1 if Exemple Emballages S.A. sells its stake.",
    "Ejemplo Logística S.A.": "In short: the company borrows from its group. It owes its group EUR 3.25 per share, 9.3 times its earnings per share. We estimate that deducting the interest on its group loans saves it about EUR 7.6 million of corporate income tax a year, about 11% of its net income. Its group loans rose by EUR 50 million in 2025 (0.2 times EBITDA); the company states a purpose (section 3). Not found in the annual reports 2022–2025 and the company's announcements: the name of L1's group counterparty; L1's interest rate and maturity; whether L1 can be repaid early; what happens to L1 if Sample Logistics Inc. sells its stake."
}

FIXTURE_FILES = {
    "loss": "FiLaby_workbook_v0.62_ExampleSA_loss.xlsx",
    "country_not_stated": "FiLaby_workbook_v0.62_ExampleSA_country_not_stated.xlsx",
    "deposits_gaps": "FiLaby_workbook_v0.62_ExampleSA_deposits_gaps.xlsx",
    "three_loans": "FiLaby_workbook_v0.62_ExampleSA_three_loans.xlsx",
    "largest_domestic": "FiLaby_fixture_EjemploLogistica_largest_loan_domestic.xlsx"
}

FIXTURE_TEXT = {
    "loss": "In short: the company borrows from its group. It owes its group EUR 6.62 per share. We estimate that deducting the interest saves it about EUR 18.5 million of corporate income tax a year. Its group loans rose by EUR 800 million in 2025 (0.8 times EBITDA), in the same year as a dividend four times the usual one. Not found in the annual reports 2022–2025 and the company's announcements: a stated purpose of the rise in 2025; whether L1 can be repaid early; what happens to L1 if Example Holding SE sells its stake.",
    "country_not_stated": "In short: the company borrows from its group. It owes its group EUR 6.62 per share, 5.1 times its earnings per share. We estimate that deducting the interest saves it about EUR 18.5 million of corporate income tax a year, about 4% of its net income. Its group loans rose by EUR 800 million in 2025 (0.8 times EBITDA), in the same year as a dividend four times the usual one. Not found in the annual reports 2022–2025 and the company's announcements: a stated purpose of the rise in 2025; the name and country of L1's group counterparty; whether L1 can be repaid early; what happens to L1 if Example Holding SE sells its stake.",
    "deposits_gaps": "In short: the company both borrows from its group and deposits cash with it. It owes its group EUR 6.62 per share, 5.1 times its earnings per share, and has deposits of EUR 0.35 per share with the group, 0.3 times. On net, the company owes the group EUR 6.26 per share. We estimate that deducting the interest on L1 saves it about EUR 18.5 million of corporate income tax a year, about 4% of its net income. The tax on the interest earned on D1 is not known. Its group loans rose by EUR 800 million in 2025 (0.8 times EBITDA), in the same year as a dividend four times the usual one. Not found in the annual reports 2022–2025 and the company's announcements: a stated purpose of the rise in 2025; the interest on D1; whether L1 can be repaid early; D1's interest rate; what happens to L1 and D1 if Example Holding SE sells its stake.",
    "three_loans": "In short: the company borrows from its group. It owes its group EUR 8.09 per share, 6.2 times its earnings per share. We estimate that deducting the interest on its group loans saves it about EUR 23.5 million of corporate income tax a year, about 5% of its net income. Its group loans rose by EUR 800 million in 2025 (0.8 times EBITDA), in the same year as a dividend four times the usual one. Not found in the annual reports 2022–2025 and the company's announcements: a stated purpose of the rise in 2025; whether L1 can be repaid early; what happens to L1 if Example Holding SE sells its stake.",
    "largest_domestic": "In short: the company borrows from its group. It owes its group EUR 6.00 per share, 17.1 times its earnings per share. We estimate that deducting the interest on its group loans saves it about EUR 7.6 million of corporate income tax a year, about 11% of its net income. Its group loans rose by EUR 100 million in 2025 (0.4 times EBITDA); the company states a purpose (section 3). Its group loans rose by EUR 510 million in 2024 (2.0 times EBITDA). Not found in the annual reports 2022–2025 and the company's announcements: a stated purpose of the rise in 2024; whether L1 can be repaid early; what happens to L1 if Sample Logistics Inc. sells its stake."
}


def in_short(doc):
    return intro_paragraph(doc, "In short")


def fixture_doc(key):
    run = run_of("in_short_" + key, [FIXTURES / FIXTURE_FILES[key]])
    return next(d for d in run.bundle["documents"] if d["kind"] == "company")


@pytest.mark.parametrize("name", list(SPAIN), ids=["example", "envases", "logistica"])
def test_in_short_spain(spain, name):
    assert norm(in_short(spain.doc(name))) == norm(SPAIN[name])


@pytest.mark.parametrize("key", list(FIXTURE_FILES))
def test_in_short_cases(key):
    assert norm(in_short(fixture_doc(key))) == norm(FIXTURE_TEXT[key])


# ------------------------------------------------------------------ single rules, so that a failure points at one sentence

def test_opening_both(spain):
    assert in_short(spain.doc("Ejemplo Envases S.A.")).startswith(
        "In short: the company both borrows from its group and deposits cash with it.")


def test_on_net(spain):
    assert "On net, the group owes the company EUR 0.67 per share." in in_short(spain.doc("Ejemplo Envases S.A."))


def test_share_of_net_income(spain):
    assert ", about 4% of its net income." in in_short(spain.doc("Example S.A."))


def test_loss_no_multiples_no_share():
    t = in_short(fixture_doc("loss"))
    assert "It owes its group EUR 6.62 per share." in t and "times its earnings" not in t and "net income" not in t


def test_deposit_tax_not_known():
    assert "The tax on the interest earned on D1 is not known." in in_short(fixture_doc("deposits_gaps"))


def test_purpose_stated_points_to_section_3(spain):
    assert "; the company states a purpose (section 3)." in in_short(spain.doc("Ejemplo Logística S.A."))


def test_flow_with_dividend_fact(spain):
    assert ("Its group loans rose by EUR 800 million in 2025 (0.8 times EBITDA), in the same year as a dividend four "
            "times the usual one.") in in_short(spain.doc("Example S.A."))
