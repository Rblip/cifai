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
    m = re.search(r"The break-even stake test covers each company's largest group loan, together ([\d.]+%) of the "
                  r"group loans by amount owed\.", text)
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
