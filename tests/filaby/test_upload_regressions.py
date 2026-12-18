"""Regression tests for the company, country and overview pages of a single upload.

1. Vary only the specified cells in an in-memory copy of an invented Spain workbook.
2. Check incomplete and repaid positions, tax totals and lender identification.
3. Check percentage units and the public output of the committee access table.
"""
import json

import pytest

from conftest import FIXTURES, SITE, Run, rows, tables


# 1. Keep all other values, including the saved Excel calculation caches, unchanged.
SA = FIXTURES / "FiLaby_workbook_v0.62_ExampleSA_recalculated.xlsx"
ENVASES = SITE / "workbooks" / "FiLaby_fixture_EjemploEnvases_v2.xlsx"


def upload(monkeypatch, path, changes):
    import company
    load = company.load_workbook

    def read_variant(*args, **kwargs):
        book = load(*args, **kwargs)
        for sheet, edits in changes.items():
            for cell, value in edits.items():
                book[sheet][cell] = value
        return book

    monkeypatch.setattr(company, "load_workbook", read_variant)
    return Run([path])


# 2. A missing chart or a position with no outstanding amount must not prevent
# the borrower, home country and overview from being shown together.
def test_deposit_only_upload(monkeypatch):
    run = upload(monkeypatch, SA, {"Positions": {"D6": "owed by the group"},
                                   "Values": {"L54": 74, "T54": 74000}})
    assert len(run.docs) == 3
    assert "break_even_ladder" not in json.dumps(run.doc("overview"))
    assert run.doc("country-es")["metrics"][0]["value"] == "none known"
    assert run.countries[0]["effects"]["deposit"]["interest"] == 74000


def test_overview_without_tax_rate(monkeypatch):
    run = upload(monkeypatch, SA, {"Shared inputs": {"B15": None}})
    assert len(run.docs) == 3
    assert "break_even_ladder" not in json.dumps(run.doc("overview"))


@pytest.mark.parametrize("file,row,symbol", [(SA, 50, "S"), (ENVASES, 59, "C")])
@pytest.mark.parametrize("closing", [0, None, "NOT_FOUND"])
def test_closing_balance(monkeypatch, file, row, symbol, closing):
    cache = 0 if closing == 0 else None
    run = upload(monkeypatch, file, {"Values": {f"L{row}": closing, f"T{row}": cache},
                                     "Parameters": {"G12" if symbol == "S" else "G13": cache}})
    assert len(run.docs) == 3
    company = next(iter(run.companies.values()))
    if closing != 0:
        assert company["results"]["D4"] is None
        assert company["results"]["D5"] is None
        if symbol == "S":
            assert run.countries[0]["tested_share"] is None
    if symbol == "C" and closing == 0:
        assert company["results"]["D4"] == pytest.approx(3600)


def test_second_foreign_loan_counts_at_home_only(monkeypatch):
    # All monetary outputs below are EUR thousands. The extra loan adds EUR 1m
    # interest and EUR 250,000 home tax relief. C1's foreign tax is unchanged.
    run = upload(monkeypatch, SA, {
        "Positions": {"B7": "Another lender", "C7": "FR", "D7": "owed to the group", "E7": "N"},
        "Values": {"L58": 20, "M58": "m", "T58": 20000, "L59": 20, "M59": "m",
                   "T59": 20000, "L63": -1, "M63": "m", "T63": -1000},
    })
    d = run.countries[0]
    loans = d["effects"]["loan"]
    assert loans["interest"] == 75000
    assert loans["home"] == (-18750, -18750)
    assert loans["abroad"] == pytest.approx((4440, 4440))
    assert loans["net"] == pytest.approx((-14310, -14310))
    assert loans["countries"] == ["FR", "NL"]
    assert run.doc("country-es")["metrics"][1]["detail"] == "Interest on the tested loans only"
    assert d["tested_share"] == pytest.approx(2250 / 2270)
    assert d["companies"][0]["positions"][1]["break_even"] is None


def test_duplicate_entry_identifies_both_rows(monkeypatch):
    with pytest.raises(ValueError) as error:
        upload(monkeypatch, SA, {"Positions": {"B8": "Example Finance B.V.", "C8": "NL",
                                               "D8": "owed to the group"}})
    for location in ("Positions!B6:D6", "P1", "Positions!B8:D8", "P3"):
        assert location in str(error.value)
    assert "No usable company workbook" not in str(error.value)


@pytest.mark.parametrize("note,expected", [("Country not disclosed by the lender", "not found"),
                                           (None, "missing")])
def test_undisclosed_country_and_blank_input_are_distinct(monkeypatch, note, expected):
    run = upload(monkeypatch, SA, {"Positions": {"C6": None, "I6": note}})
    status = run.countries[0]["all_positions"][0][2]
    assert status["country"] == expected


def tax_rows(run):
    return rows(tables(run.doc("country-es")["sections"][0])[0])


def test_separate_loans_with_and_without_country(monkeypatch):
    # One lender in the Netherlands, one whose location is not stated.
    # Only the first loan enters the cross-border net. Both have home relief.
    run = upload(monkeypatch, SA, {
        "Positions": {"B7": "Another lender", "D7": "owed to the group", "E7": "N"},
        "Values": {"L58": 20, "M58": "m", "T58": 20000, "L59": 20, "M59": "m",
                   "T59": 20000, "L63": -1, "M63": "m", "T63": -1000},
    })
    loans = run.countries[0]["effects"]["loan"]
    assert loans["interest"] == 74000
    assert loans["home"] == (-18500, -18500)
    assert loans["net"] == pytest.approx((-14060, -14060))
    r = tax_rows(run)
    i = next(i for i, row in enumerate(r) if row[0].endswith("country not stated"))
    assert r[i - 1][0].startswith("Net change")
    assert r[i + 1][1:] == ["-0.3", "-0.2%"]


def test_each_loans_block_uses_its_own_borrowers():
    # The second borrower, Envases, owes EUR 28m of tax. Adding it must not
    # change the percentage on the EUR 18.5m saved by the first borrower.
    run = Run([FIXTURES / "FiLaby_workbook_v0.62_ExampleSA_country_not_stated.xlsx", ENVASES])
    r = tax_rows(run)
    i = next(i for i, row in enumerate(r) if row[0].endswith("country not stated"))
    assert r[0][2] == "of Ejemplo Envases S.A.'s"
    assert r[i][2].startswith("of Example S.A.")
    assert r[i + 1][1:] == ["-18.5", "-12.6%"]


def test_missing_tax_paid_does_not_remove_a_known_amount(monkeypatch):
    run = upload(monkeypatch, SA, {"Tax paid": {"F6": None}})
    home = next(row for row in tax_rows(run) if row[0].startswith("Tax saving in Spain"))
    assert home[1:] == ["-18.5", "n.a."]


def test_repaid_loan_excluded_from_current_country_tax(monkeypatch):
    run = upload(monkeypatch, SA, {"Values": {"L50": 0, "T50": 0}, "Parameters": {"G12": 0}})
    assert run.countries[0]["all_positions"] == []
    assert run.doc("country-es")["metrics"][0]["value"] == "none known"
    assert tax_rows(run)[0][1] == "none known"
    assert tax_rows(run)[1][1] == "n.a."


def test_unrelated_lender_accounts_are_not_reused(monkeypatch):
    run = upload(monkeypatch, SA, {"Positions": {"B6": "Another lender B.V."}})
    c = next(iter(run.companies.values()))
    p = c["positions"][0]
    assert p["is_c1"] and not p["has_funding_inputs"]
    assert p["lender_tax"] == [0, p["country_rate"]]
    assert c["results"]["B4"] == pytest.approx([0, 74000 * p["country_rate"]])
    assert c["results"]["D1"] == 18500
    assert any("C1" in w and "accounts" in w for w in c["warnings"])


# 3. Percent units differ between the Spain fixtures and the current template.
def test_percentage_comparisons(spain, sa062):
    for c in [spain.company("Example S.A."), sa062.company("Example S.A. (invented)")]:
        rows = {r["code"]: r for r in c["differences"]}
        assert rows["A5"]["team"] == pytest.approx(0.04)
        assert rows["A5"]["status"] == "matches"
        assert rows["D2"]["team"] == pytest.approx(0.126, abs=0.0005)


def test_access_notes_are_private(spain):
    from country import _access_rows
    c = spain.company("Example S.A.")
    committees = {"publication": {}, "access": [
        {"firm": c["name"], "route": "register", "result": "worked",
         "publisher_venue": "Contact student Private Person 12345678, personal@example.org"}]}
    row = _access_rows({"companies": [c]}, committees)[0]
    assert row[-1] == "register: worked (1)"
    for private in ("Private Person", "12345678", "personal@example.org"):
        assert private not in str(row)


def test_publisher_and_venue_are_distinct_from_personal_notes(spain):
    from country import _access_rows
    c = spain.company("Example S.A.")
    committees = {"publication": {}, "access": [
        {"firm": c["name"] + " (parent group)", "route": "https://example.org/path?email=personal@example.org",
         "result": "worked", "publisher_venue": "publisher: " + c["parent"] +
         "; where: register; reviewed by Private Person 12345678"}]}
    row = _access_rows({"companies": [c]}, committees)[0]
    assert c["parent"] in row[3] and "register" in row[3]
    assert "worked" in row[4]
    assert "Private Person" not in str(row) and "personal@" not in str(row)


def test_c1_document_issuer_conflict(monkeypatch):
    run = upload(monkeypatch, SA, {"Positions": {"B6": "Different lender"},
                                   "Entities": {"B10": "Different lender"}})
    c = next(iter(run.companies.values()))
    assert not c["positions"][0]["has_funding_inputs"]
    assert c["results"]["B4"] == pytest.approx([0, 74000 * c["positions"][0]["country_rate"]])


def test_legacy_percentage_points(monkeypatch):
    old = SITE / "workbooks" / "FiLaby_fixture_ExampleSA_v3.xlsx"
    run = upload(monkeypatch, old, {"Our results": {"F23": -1.5}})
    rows = {r["code"]: r for r in run.company("Example S.A.")["differences"]}
    assert rows["B9"]["team"] == -0.015
    assert rows["B9"]["status"] == "difference"
