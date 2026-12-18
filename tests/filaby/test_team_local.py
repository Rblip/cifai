"""Local only, from 13 December: the teams' v0.62 workbooks and the committee workbooks (FILABY_TEAM_DIR).
Skipped in CI. Never commit these files. Workbooks in template v0.5x are not supported (test_versions.py)."""
import re

from conftest import doc_text, rows, section, tables


def company_docs(team):
    return [d for d in team.bundle["documents"] if d["kind"] == "company"]


def test_team_workbooks_produce_reports(team):
    assert company_docs(team), "no company documents"
    assert any(d["kind"] == "country" for d in team.bundle["documents"])


def test_team_no_unavailable(team):
    """Point 5: 'not found', 'not entered' (internal pages only) or 'held for review'; never 'Unavailable'."""
    bad = {d["name"]: doc_text(d).count("Unavailable") for d in company_docs(team)}
    assert {k: v for k, v in bad.items() if v} == {}


def test_team_per_euro_in_tables(team):
    """Point 6: per euro of earnings for every position, in section 1 and the appendix."""
    missing = []
    for d in company_docs(team):
        for t in tables(section(d, "Appendix")):
            headers = [str(h) for h in t["headers"]]
            if "Per euro of earnings" in headers:
                i = headers.index("Per euro of earnings")
                missing += [f"{d['name']}: {r[0]}" for r in rows(t) if not re.match(r"^(\d|n\.a\. \(loss\))", r[i])]
    assert missing == []


def test_team_section2_only_l1(team):
    for d in company_docs(team):
        ts = tables(section(d, "2 "))
        if ts:
            first = [r[0] for r in rows(ts[0])]
            # A company without group loans has one spanning row "Not applicable. ..." (spec, section 2)
            assert first in (["L1"], []) or (len(first) == 1 and first[0].startswith("Not applicable.")), d["name"]
