"""Tests update 12 (D-160, D-184): gap words on every page.

No page shows a catch-all word ("Unavailable", "Unrecorded", "No company amount available", ...) or an amount with a gap
word inside it ("EUR not known million"). A gap says why: "not found" (searched, not published), "not known" (depends
on a figure not found or not entered), "n.a." (does not apply), "none known" (no positions), and "not entered" for an
empty workbook cell, which the course team fills before publication.

Fixture germany_gaps: germany_ranges with the parent's stake NOT_FOUND and the interest on the loan from the parent
(P2) and on the deposit in Germany (P3) left empty.
"""
import re

import pytest

from conftest import doc_text, norm

CATCH_ALL = [r"[Uu]navailable", r"[Uu]nrecorded", r"\bworkbook\b", r"\bsubmitted\b", r"source register",
             r"\(P\d+\)", r"\[web address\]", r"\d million (?:EUR|PLN)\b", r"\b0\.0 times\b", r"No company amount available", r"No attempt recorded",
             r"not known million", r"not found million", r"\b(?:EUR|PLN) not\b", r"\bNone\b(?! found\.| of\b)"]

FIXTURES = ["spain", "sa062", "c1_not_named", "c1_smaller", "lender_combined", "country_not_stated",
            "largest_domestic", "rate_before_swaps", "cns_rate", "deposits_gaps", "loss", "germany_ranges",
            "germany_gaps"]


def all_text(run):
    out = []
    for d in run.bundle["documents"]:
        out.append(doc_text(d))
        for m in d.get("metrics") or []:
            out.append(" ".join(str(m.get(k) or "") for k in ("label", "value", "qualifier", "detail")))
    return norm("\n".join(out))


@pytest.mark.parametrize("fixture", FIXTURES)
def test_no_catch_all_words(request, fixture):
    t = all_text(request.getfixturevalue(fixture))
    found = [p for p in CATCH_ALL if re.search(p, t)]
    assert found == []


def company(run):
    return next(d for d in run.bundle["documents"] if d["kind"] == "company")


def country(run):
    return next(d for d in run.bundle["documents"] if d["kind"] == "country")


def card(doc, label):
    return next(m for m in doc["metrics"] if m["label"] == label)


def test_stake_not_found(germany_gaps):
    assert card(company(germany_gaps), "Parent’s stake")["value"] == "not found"


def test_domestic_line_saving_not_known(germany_gaps):
    t = norm(doc_text(country(germany_gaps)))
    assert ("Loans from group counterparties in Germany: 1 company, EUR 300.0 million owed; the interest is taxed in "
            "Germany (tax saving: not known; within a tax group, no tax is saved).") in t


def test_empty_cell_not_entered(germany_gaps):
    """The transparency table names the empty cell as not entered (not 'missing')."""
    t = norm(doc_text(country(germany_gaps)))
    assert "Example S.A. (invented), L2: not entered" in t   # D-187: no workbook IDs such as (P2)
    assert "(1 not entered)" in t
    assert not re.search(r"\(P\d\): missing", t)


def test_country_cards_none_known(country_not_stated):
    """No loan from a lender whose country abroad is known: the cards say none known, as section 1 does."""
    doc = country(country_not_stated)
    assert card(doc, "Tax saving at home")["value"] == "none known"
    assert card(doc, "Tax on the interest abroad")["value"] == "none known"
    assert not card(doc, "Tax saving at home").get("qualifier")


def test_no_catch_all_words_local(team):
    """Local only (FILABY_TEAM_DIR, skipped in CI): the same check on real workbooks, e.g. the course team's reference
    workbooks with the committee workbooks. Also lists the cells still "not entered" (to fill before publication)."""
    t = all_text(team)
    found = [p for p in CATCH_ALL if re.search(p, t)]
    assert found == []


def test_nothing_not_entered_local(team):
    """Local only: before publication, no page shows "not entered" (every cell holds a value or NOT_FOUND)."""
    t = all_text(team)
    hits = sorted(set(m.group(0) for m in re.finditer(r"[^;|.\n]{0,60}not entered", t)))
    assert hits == []
