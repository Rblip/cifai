"""D-176 and D-177: the two charts, as data blocks (method specification, section "Charts").

A chart is a block {"type": "chart", "chart": {...}, "text": "..."} in a section of the document. The web page and
the PDF draw it from that block; the tests check the data and the plain-text version, not the picture.
"""
import pytest

from conftest import doc_text, norm, section, tables

LOAN_PARAGRAPH = (
    "A company that borrows from its group saves tax at home; the group gets only its own share of that saving, while "
    "the tax on the interest falls on the group alone. The loan lowers the group's tax only if the group owns more than "
    "the break-even stake: the tax on the interest divided by the tax saving at home. How much tax a group lender pays "
    "on the interest depends on the tax rules of its country and on how it is financed: a lender funded with its own "
    "capital is taxed on all the interest; one funded with borrowed money pays tax only on its margin, the difference "
    "between the interest it earns and the interest it pays. Shown for each company's largest group loan from abroad "
    "(or its largest group loan where none is from abroad) where the test gives a result. The shaded part shows the "
    "stakes at which the group gains; the black line is the group's stake. The test is explained at [web address].")

LADDER_HEADING = "3 Tax: how much of the borrowing company must the group own?"
LADDER_P1 = (
    "A company that borrows from its group deducts the interest from its taxable profit, so its corporate income tax "
    "falls. That tax saving goes to all its shareholders, so the group gets only its own share of it. The group lender "
    "pays tax on the interest, and that tax falls on the group alone. The loan lowers the group's tax only if the group "
    "owns more than the break-even stake: the tax on the interest divided by the tax saving at home.")
LADDER_P2 = (
    "How much tax a group lender pays on the interest depends on the tax rules of its country and on how it is "
    "financed: a lender funded with its own capital is taxed on all the interest; one funded with borrowed money pays "
    "tax only on its margin, the difference between the interest it earns and the interest it pays. Each row is "
    "therefore a scenario for how much tax the lender pays on 100 of interest; the countries listed are those of the "
    "group counterparties abroad whose country is known. The shaded part "
    "shows the stakes at which the group would gain; a company's line crossing a shaded bar: the group would gain, "
    "elsewhere it would lose.")
LADDER_TAKEAWAYS = (
    "Take-aways. In Spain, a group loan lowers the group's tax only if the lender pays less tax on 100 of interest than "
    "the group's stake times 25: at Example S.A. (70%) less than about 18, at Ejemplo Envases S.A. (60%) about 15, at "
    "Ejemplo Logística S.A. (55%) about 14. At 25 or more, it raises the group's tax at any stake.")
LADDER_NOTE = (
    "In bold: the country of a known group lender to a company in that country. ≈: full rate on interest income near "
    "the row's level. Assumed throughout: every loan and deposit is on market terms (at arm's length), its interest "
    "deductible in full. The lender is assumed to be owned in full by the group. Not included: withholding tax on "
    "interest. Companies without group loans are not shown.")


def charts(sec):
    return [b for b in sec["blocks"] if b.get("type") == "chart"]


def texts(sec):
    return [norm(str(b.get("text", ""))) for b in sec["blocks"] if b.get("type") in ("paragraph", "note")]


def country(run):
    return next(d for d in run.bundle["documents"] if d["kind"] == "country")


def overview(run):
    return next(d for d in run.bundle["documents"] if d["kind"] == "overview")


# ------------------------------------------------------------------ D-176: country page

def loan_chart(spain):
    sec = section(spain.doc("country-es"), "The break-even stake")
    found = charts(sec)
    assert len(found) == 1
    return sec, found[0]


def test_loan_section_and_paragraph(spain):
    sec, _ = loan_chart(spain)
    assert sec["heading"] == "The break-even stake"
    assert norm(LOAN_PARAGRAPH) in texts(sec)


def test_loan_section_after_section_1(spain):
    heads = [s["heading"] for s in spain.doc("country-es")["sections"]]
    assert heads.index("The break-even stake") == heads.index(next(h for h in heads if h.startswith("1 "))) + 1


def test_loan_rows_only_known_results(spain):
    _, ch = loan_chart(spain)
    assert ch["chart"]["kind"] == "break_even_loans"
    assert [r["label"] for r in ch["chart"]["rows"]] == ["Example S.A.", "Ejemplo Envases S.A."]


def test_loan_row_example(spain):
    r = loan_chart(spain)[1]["chart"]["rows"][0]
    assert r["sublabel"] == "loan from Example Finance B.V. (the Netherlands); the lender pays 6 on 100 of interest"
    assert r["break_even"] == pytest.approx(0.24, abs=1e-6) and r["stake"] == pytest.approx(0.70, abs=1e-6)
    assert r["result"] == "gains above 24%: the group owns 70%, so the loan lowers the group's tax"


def test_loan_row_above_100(spain):
    r = loan_chart(spain)[1]["chart"]["rows"][1]
    assert r["sublabel"] == "loan from Exemple Emballages S.A. (France); the lender pays 25.8 on 100 of interest"
    assert r["break_even"] == pytest.approx(1.032, abs=1e-6) and r["stake"] == pytest.approx(0.60, abs=1e-6)
    assert r["result"] == "no stake is enough: the loan raises the group's tax"


def test_loan_chart_text(spain):
    t = norm(loan_chart(spain)[1]["text"])
    assert ("Example S.A.: gains above 24%: the group owns 70%, so the loan lowers the group's tax; "
            "Ejemplo Envases S.A.: no stake is enough: the loan raises the group's tax") in t


def test_no_loan_section_without_known_result(country_not_stated):
    heads = [s["heading"] for s in country(country_not_stated)["sections"]]
    assert "The break-even stake" not in heads


def test_takeaways_without_test_sentences(spain):
    t = norm(doc_text(spain.doc("country-es")))
    assert "The break-even stake test covers" not in t and "We estimate that for" not in t


# ------------------------------------------------------------------ D-177: overview, rate ladder

def ladder(spain):
    sec = section(overview(spain), "3 Tax")
    found = charts(sec)
    assert len(found) == 1
    return sec, found[0]["chart"], found[0]


def test_ladder_section_texts(spain):
    sec, _, _ = ladder(spain)
    assert sec["heading"] == LADDER_HEADING
    t = texts(sec)
    for p in (LADDER_P1, LADDER_P2, LADDER_TAKEAWAYS, LADDER_NOTE):
        assert norm(p) in t, p[:60]


def test_ladder_no_tables_no_old_labels(spain):
    sec, _, _ = ladder(spain)
    assert tables(sec) == []
    t = doc_text(overview(spain))
    assert "Tax reduced" not in t and "Tax collected" not in t


def test_ladder_panel(spain):
    _, ch, _ = ladder(spain)
    assert ch["kind"] == "break_even_ladder" and [p["country"] for p in ch["panels"]] == ["Spain"]
    p = ch["panels"][0]
    assert p["saving"] == "the borrowing company saves 25 per 100 of interest"
    assert [(c["name"], round(c["stake"], 4)) for c in p["companies"]] == [
        ("Example S.A.", 0.7), ("Ejemplo Envases S.A.", 0.6), ("Ejemplo Logística S.A.", 0.55)]


def test_ladder_rows(spain):
    rows = ladder(spain)[1]["panels"][0]["rows"]
    assert [r["tax"] for r in rows] == [5, 10, 15, 20, 25, 30]
    assert [r["label"] for r in rows] == [f"Lender's tax: {x} on 100 of interest" for x in (5, 10, 15, 20, 25, 30)]
    assert [round(r["break_even"], 4) for r in rows] == [0.2, 0.4, 0.6, 0.8, 1.0, 1.2]
    assert [r["result"] for r in rows] == ["gains above 20%", "gains above 40%", "gains above 60%", "gains above 80%",
                                           "no stake is enough (100%)", "no stake is enough (120%)"]
    assert [r.get("reference") for r in rows] == [None, None, "rate of the global minimum tax", None, None, None]


def test_ladder_countries(spain):
    rows = ladder(spain)[1]["panels"][0]["rows"]
    assert [(c["name"], c["approx"], c["bold"]) for c in rows[4]["countries"]] == [
        ("France", True, True), ("the Netherlands", True, True), ("the United States", False, True)]
    assert all(not r["countries"] for i, r in enumerate(rows) if i != 4)


def test_ladder_text(spain):
    t = norm(ladder(spain)[2]["text"])
    assert t.startswith("Spain: Lender's tax: 5 on 100 of interest: gains above 20%;")
    assert "Lender's tax: 30 on 100 of interest: no stake is enough (120%)" in t
