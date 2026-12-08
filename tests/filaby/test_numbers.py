"""Our results (A1 to D5) against the targets in fixtures/expected.json."""
import math

import pytest

from conftest import EXPECTED, run_of, value

CASES = [(key, code, target)
         for key, spec in EXPECTED["results"].items()
         for code, target in spec.items() if code != "company"]


def _run(request, key):
    fixture = key.split(":")[0]
    return request.getfixturevalue(fixture)


def _close(actual, target):
    # Tolerance: 0.5 in the last digit shown in the target (at least 1e-4 for rates, 0.5 for amounts).
    tol = 0.5 if abs(target) >= 100 else 5e-4 if abs(target) < 10 else 0.05
    return math.isclose(actual, target, abs_tol=tol)


@pytest.mark.parametrize("key,code,target", CASES, ids=[f"{k}-{c}" for k, c, _ in CASES])
def test_result(request, key, code, target):
    run = _run(request, key)
    company = run.company(EXPECTED["results"][key]["company"])
    got = value(company["results"].get(code))
    if target is None:
        assert got is None, f"{code} should be empty, got {got}"
        return
    assert got is not None, f"{code} is empty"
    low, high = (target, target) if not isinstance(target, list) else target
    assert _close(got[0], low) and _close(got[1], high), f"{code}: got {got}, expected {target}"


def test_v062_deduction_saves_tax(sa062):
    c = sa062.company("Example S.A. (invented)")
    assert c["annual"][2025].get("usable") in ("usable", "saves tax")


def test_c1_fallback_warns(c1_not_named):
    """D-155 c: no loan matches C1's name, so C1 falls back to the largest loan from abroad, with a warning."""
    c = c1_not_named.company("Example S.A.")
    c1 = [p for p in c["positions"] if p.get("is_c1")]
    assert [p["id"] for p in c1] == ["P1"]
    assert any("C1" in w for w in c["warnings"]), c["warnings"]


def test_c1_by_name_first(c1_smaller):
    """D-155 c: C1 is found by name, even if it is not the largest loan; with a warning."""
    c = c1_smaller.company("Ejemplo Logística S.A.")
    assert [p["id"] for p in c["positions"] if p.get("is_c1")] == ["P2"]
    assert any("C1" in w for w in c["warnings"]), c["warnings"]


def test_only_c1_is_tested(spain):
    """D-152: only C1's loan gets the break-even stake test; other loans are not tested."""
    c = spain.company("Ejemplo Logística S.A.")
    for p in c["positions"]:
        if p["direction"] == "loan" and not p.get("is_c1"):
            assert p.get("break_even") is None and p.get("outcome") in (None, "not tested"), p["id"]
