"""Tests update 10: values known only as ranges, and a country other than Spain (method specification D-163,
D-176, D-177, D-182).

Fixture germany_ranges: Example S.A. moved to Germany (tax saving 30 per 100 of interest; the group owns 45%). Its
loan from Example Finance B.V. (the Netherlands, statutory rate 25.8%) is tested; the lender's accounts show interest
and participation income only together with other income (D-156), so the lender pays between 15 and 25.8 on 100 of
interest and the break-even stake lies between 50% and 86%. It also has a loan from its parent in Germany
(EUR 300 million, interest EUR 12 million) and a deposit with a group company in Germany (EUR 100 million).
"""
import pytest

from conftest import doc_text, norm, section

RANGE_SENTENCE = "Where the lender's tax is known only as a range, the hatched band shows the range of the break-even stake."


def country(run):
    return next(d for d in run.bundle["documents"] if d["kind"] == "country")


def overview(run):
    return next(d for d in run.bundle["documents"] if d["kind"] == "overview")


def chart(sec):
    found = [b for b in sec["blocks"] if b.get("type") == "chart"]
    assert len(found) == 1
    return found[0]


def texts(sec):
    return [norm(str(b.get("text", ""))) for b in sec["blocks"] if b.get("type") in ("paragraph", "note")]


# ------------------------------------------------------------------ D-163, D-182: the note on domestic group loans

def test_domestic_line_loans_only_amount_owed(germany_ranges):
    """The line counts loans only (not the deposit in Germany), gives the amount owed at the end of 2025 (not the
    interest) and the tax saving on the interest of the loans: 12 x 30% = 3.6."""
    t = norm(doc_text(country(germany_ranges)))
    assert ("Loans from group counterparties in Germany: 1 company, EUR 300.0 million owed; the interest is taxed in "
            "Germany (tax saving EUR 3.6 million; within a tax group, no tax is saved).") in t


def test_domestic_line_spain_amount_owed(spain):
    """Ejemplo Logística owes EUR 150 million to a group company in Spain; interest 5.25 x 25% = 1.3."""
    t = norm(doc_text(spain.doc("country-es")))
    assert ("Loans from group counterparties in Spain: 1 company, EUR 150.0 million owed; the interest is taxed in "
            "Spain (tax saving EUR 1.3 million;") in t


# ------------------------------------------------------------------ D-176: per-loan chart with a range

def loan_row(run):
    sec = section(country(run), "The break-even stake")
    rows = chart(sec)["chart"]["rows"]
    assert len(rows) == 1
    return sec, rows[0]


def test_loan_row_range(germany_ranges):
    _, r = loan_row(germany_ranges)
    assert r["sublabel"] == ("loan from Example Finance B.V. (the Netherlands); "
                             "the lender pays between 15 and 25.8 on 100 of interest")
    assert isinstance(r["break_even"], dict)
    assert r["break_even"]["low"] == pytest.approx(0.50, abs=1e-6)
    assert r["break_even"]["high"] == pytest.approx(0.86, abs=1e-6)
    assert r["stake"] == pytest.approx(0.45, abs=1e-6)


def test_loan_row_range_result_raises(germany_ranges):
    """The group owns less than the lower end: the loan raises the group's tax."""
    _, r = loan_row(germany_ranges)
    assert r["result"] == "break-even between 50% and 86%: the group owns 45%, so the loan raises the group's tax"


def test_loan_range_sentence(germany_ranges, spain):
    sec, _ = loan_row(germany_ranges)
    assert any(t.endswith(norm(RANGE_SENTENCE)) for t in texts(sec))
    spain_sec = section(spain.doc("country-es"), "The break-even stake")
    assert not any(norm(RANGE_SENTENCE) in t for t in texts(spain_sec))


def test_loan_range_drawn(germany_ranges):
    """The web page draws the hatched band; the PDF drawing accepts the row."""
    sec, _ = loan_row(germany_ranges)
    block = chart(sec)
    assert "fl-hatch" in block["html"]
    from chart_pdf import chart_flowable
    assert chart_flowable(block) is not None


# ------------------------------------------------------------------ D-177: rate ladder outside Spain

def ladder(run):
    sec = section(overview(run), "3 Tax")
    block = chart(sec)
    return sec, block["chart"]["panels"]


def test_ladder_saving_from_home_rate(germany_ranges):
    _, panels = ladder(germany_ranges)
    assert [p["country"] for p in panels] == ["Germany"]
    assert panels[0]["saving"] == "the borrowing company saves 30 per 100 of interest"


def test_ladder_rows_from_home_rate(germany_ranges):
    rows = ladder(germany_ranges)[1][0]["rows"]
    assert [round(r["break_even"], 4) for r in rows] == [0.1667, 0.3333, 0.5, 0.6667, 0.8333, 1.0]
    assert [r["result"] for r in rows] == ["gains above 17%", "gains above 33%", "gains above 50%",
                                           "gains above 67%", "gains above 83%", "no stake is enough (100%)"]


def test_ladder_countries_from_shared_inputs(germany_ranges):
    """The Netherlands (25.8%) in the row 25, marked approximate, bold (a lender there); the parent and the deposit
    in Germany are not counterparties abroad."""
    rows = ladder(germany_ranges)[1][0]["rows"]
    assert [(c["name"], c["approx"], c["bold"]) for c in rows[4]["countries"]] == [("the Netherlands", True, True)]
    assert all(not r["countries"] for i, r in enumerate(rows) if i != 4)


def test_ladder_takeaways_from_home_rate(germany_ranges):
    sec, _ = ladder(germany_ranges)
    assert norm("Take-aways. In Germany, a group loan lowers the group's tax only if the lender pays less tax on 100 "
                "of interest than the group's stake times 30: at Example S.A. (invented) (45%) less than about 14. "
                "At 30 or more, it raises the group's tax at any stake.") in texts(sec)


def test_ladder_pdf_draws(germany_ranges):
    sec, _ = ladder(germany_ranges)
    from chart_pdf import chart_flowable
    assert chart_flowable(chart(sec)) is not None
