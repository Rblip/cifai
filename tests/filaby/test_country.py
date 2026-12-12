"""Spain country page (D-152): the break-even stake test over the loans tested."""
import re

from conftest import EXPECTED, doc_text, norm, rows, tables

E = EXPECTED["country_es"]


def page(spain):
    return norm(doc_text(spain.doc("country-es")))


def pct_in(text, share):
    """The share appears as a percentage rounded to 0 or 1 decimal."""
    options = {f"{share * 100:.0f}%", f"{share * 100:.1f}%"}
    return any(o in text for o in options)


def test_tested_share_and_outcomes(spain):
    """D-174: the take-aways report the test only for loans whose result is known; no share 'not known'."""
    text = page(spain)
    m = re.search(r"The break-even stake test covers each company's largest group loan from abroad \(or its largest "
                  r"group loan where none is from abroad\) where the tax the lender pays on the interest is "
                  r"published, together ([\d.]+%) of the group loans by amount owed\.", text)
    assert m and pct_in(m.group(1), E["known_share"])
    for key in ("above_of_known", "below_of_known"):
        assert pct_in(text, E[key]), key
    assert "would require information not found" not in text


def test_tax_collected_abroad_range(spain):
    lo, hi = E["tax_abroad"]
    assert f"+{lo / 1000:.1f} to +{hi / 1000:.1f}" in page(spain)


def test_funding_found_row(spain):
    found = [r for t in tables_of(spain) for r in rows(t) if r[0].startswith("Group counterparty's funding and tax")]
    assert found and found[0][3] == E["funding_found"]


def test_funding_row_label(spain):
    found = [r for t in tables_of(spain) for r in rows(t) if r[0].startswith("Group counterparty's funding and tax")]
    assert found[0][0] == "Group counterparty's funding and tax (loans from abroad or from a country not stated)"


def test_outcome_sentence_wording(spain):
    """D-174, reference wording (reference_v071/spain_page_body.tex, take-aways)."""
    assert ("We estimate that for 88% of these loans, the group held more than the break-even stake, so they "
            "lowered the group's tax; for 12% it held less, so they raised it.") in page(spain)


def tables_of(spain):
    return [t for s in spain.doc("country-es")["sections"] for t in tables(s)]


# ------------------------------------------------------------------ D-157: lender's country not stated

def section1_rows(run, page_id):
    return [r for t in tables(section_of(run.doc(page_id), "1 ")) for r in rows(t)]


def section_of(doc, prefix):
    return next(s for s in doc["sections"] if s["heading"].startswith(prefix))


def test_country_not_stated_block(country_not_stated):
    """D-157, D-171, D-172: a block of its own; the tax saving at home counted in full; no row for the lender's tax
    (the note says it is not known)."""
    r = section1_rows(country_not_stated, "country-es")
    labels = [x[0] for x in r]
    i = next(k for k, l in enumerate(labels) if l.startswith("Loans from group counterparties, country not stated"))
    assert r[i + 1][0] == "Tax saving in Spain: the interest is deducted from taxable profit"
    assert r[i + 1][1:3] == ["-18.5", "-12.6%"]
    assert i + 2 == len(r) or r[i + 2][0].startswith(("Loans from", "Deposits with"))
    assert not [l for l in labels if l.startswith("Tax collected")] and "Tax on the interest abroad" not in labels[i:i + 2]
    from conftest import norm
    assert "so the tax on the interest at the lender is not known" in norm(doc_text(country_not_stated.doc("country-es")))


def test_country_not_stated_not_in_abroad_block(country_not_stated):
    r = section1_rows(country_not_stated, "country-es")
    abroad = [x for x in r if x[0].startswith("Loans from group counterparties abroad")]
    assert abroad and abroad[0][1] == "none known"


# ------------------------------------------------------------------ D-170: % of the companies concerned

def s1_table(run):
    return tables(section_of(run.doc("country-es"), "1 "))[0]


def test_d170_percent_column_header(spain):
    from conftest import cell_text
    assert cell_text(s1_table(spain)["headers"][2]) == "% of the corporate income tax of the companies concerned"


def test_d170_block_bases(spain):
    """Each block's base is named in its heading row: all three borrow from abroad; one company deposits abroad."""
    r = rows(s1_table(spain))
    heads = {x[0]: x for x in r if x[0].startswith(("Loans from group counterparties", "Deposits with group"))}
    assert heads["Loans from group counterparties abroad"][2] == "of the three companies'"
    assert heads["Deposits with group counterparties abroad"][2] == "of Ejemplo Envases S.A.'s"


def test_d170_deposit_percentages(spain):
    """Deposits block: % of Ejemplo Envases S.A.'s corporate income tax (EUR 28 million), not of all three companies'."""
    r = rows(s1_table(spain))
    i = next(k for k, x in enumerate(r) if x[0] == "Deposits with group counterparties abroad")
    pct = [x[2] for x in r[i + 1:] if x[0].startswith(("Tax on the interest earned", "Tax saving abroad", "Net change"))]
    assert pct == [E["deposits_pct"][0], E["deposits_pct"][1], E["deposits_pct"][2]]


def test_d170_loan_percentages_unchanged(spain):
    r = rows(s1_table(spain))
    i = next(k for k, x in enumerate(r) if x[0] == "Loans from group counterparties abroad")
    assert r[i + 2][0].startswith("Tax saving in Spain") and r[i + 2][2] == "-14.2%"


def test_d170_note_gives_bases(spain):
    from conftest import norm
    t = norm(doc_text(spain.doc("country-es")))
    assert re.search(r"Percentages: of the corporate income tax paid for 2025 by the companies concerned[^:]*: "
                     r"the three companies EUR 198 million; Ejemplo Envases S\.A\. EUR 28 million\.", t)


# ------------------------------------------------------------------ D-169 and D-171: below the table

def test_d169_sentence_below_table(spain):
    from conftest import norm
    t = norm(doc_text(spain.doc("country-es")))
    assert "The group gets only its share of the tax saving, but bears all the tax on the interest." in t
    assert "see the break-even test at" not in t   # D-171: no stakes, no pointer


# ------------------------------------------------------------------ D-173: section 3 rows

def test_d173_section3_rows(spain):
    labels = [r[0] for t in tables_of(spain) for r in rows(t)]
    assert "Repaying early; what happens if the company is sold" in labels
    assert not [l for l in labels if "Ending early" in l or "ended early" in l]
    assert "Deducting the interest saves tax (tax paid; interest below the legal cap)" in labels
