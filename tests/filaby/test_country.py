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
    text = page(spain)
    m = re.search(r"The break-even stake test covers each company's largest group loan from abroad \(or its largest "
                  r"group loan where none is from abroad\), together ([\d.]+%) of the group loans by amount owed\.", text)
    assert m and pct_in(m.group(1), E["tested_share"])
    for key in ("above", "below", "not_known"):
        assert pct_in(text, E[key]), key


def test_tax_collected_abroad_range(spain):
    lo, hi = E["tax_abroad"]
    assert f"+{lo / 1000:.1f} to +{hi / 1000:.1f}" in page(spain)


def test_funding_found_row(spain):
    found = [r for t in tables_of(spain) for r in rows(t) if r[0].startswith("Group counterparty's funding and tax")]
    assert found and found[0][3] == E["funding_found"]


def test_funding_row_label(spain):
    found = [r for t in tables_of(spain) for r in rows(t) if r[0].startswith("Group counterparty's funding and tax")]
    assert found[0][0] == "Group counterparty's funding and tax (largest loan of each company)"


def test_outcome_sentence_wording(spain):
    """Reference wording (spain_page_body.tex, take-aways)."""
    assert ("We estimate that for 74% of the loans tested, the group held more than the break-even stake, so these "
            "loans lowered the group's tax. For 10% it held less, so they raised it. For 16%, computing the "
            "break-even stake would require information not found in the published reports.") in page(spain)


def tables_of(spain):
    return [t for s in spain.doc("country-es")["sections"] for t in tables(s)]


# ------------------------------------------------------------------ D-157: lender's country not stated

def section1_rows(run, page_id):
    return [r for t in tables(section_of(run.doc(page_id), "1 ")) for r in rows(t)]


def section_of(doc, prefix):
    return next(s for s in doc["sections"] if s["heading"].startswith(prefix))


def test_country_not_stated_block(country_not_stated):
    """D-157: a block of its own; tax reduced at home counted in full; tax collected 'not known'."""
    r = section1_rows(country_not_stated, "country-es")
    labels = [x[0] for x in r]
    i = next(k for k, l in enumerate(labels) if l.startswith("Loans from group counterparties whose country is not stated"))
    assert r[i + 1][0] == "Tax reduced in Spain by deducting the interest from taxable earnings"
    assert r[i + 1][1:3] == ["-18.5", "-12.6%"]
    assert r[i + 2][0] == "Tax collected by the group counterparty" and r[i + 2][1] == "not known"


def test_country_not_stated_not_in_abroad_block(country_not_stated):
    r = section1_rows(country_not_stated, "country-es")
    abroad = [x for x in r if x[0].startswith("Loans from group counterparties abroad")]
    assert abroad and abroad[0][1] == "none known"
