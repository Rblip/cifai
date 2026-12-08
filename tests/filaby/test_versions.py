"""Template versions. The site reads v0.62 (and v0.61, the Spain example). Workbooks in template
v0.5, v0.52 or v0.54 are rejected with a clear message: from 13 December every team works in v0.62."""
import shutil
from pathlib import Path

import openpyxl
import pytest

from conftest import FIXTURES

V054 = FIXTURES / "FiLaby_workbook_v0.54_ExampleSA.xlsx"


def relabelled(tmp_path, version):
    """The v0.54 fixture with the version in Values!A1 changed (only A1 is read for the check)."""
    target = tmp_path / f"FiLaby_workbook_v{version}_ExampleSA.xlsx"
    if version == "0.54":
        shutil.copy(V054, target)
        return target
    wb = openpyxl.load_workbook(V054)
    wb["Values"]["A1"] = f"FiLaby company workbook v{version}: Values"
    wb.save(target)
    return target


def prepare(paths):
    from pages_engine import prepare_reports
    return prepare_reports([Path(p) for p in paths], [], dict(included=[], omitted=[], notes=[]))


@pytest.mark.parametrize("version", ["0.5", "0.52", "0.54"])
def test_old_template_is_rejected_with_a_clear_message(tmp_path, version):
    path = relabelled(tmp_path, version)
    with pytest.raises(ValueError) as info:
        prepare([path])
    message = str(info.value)
    assert path.name in message
    assert f"template v{version}" in message
    assert "v0.62" in message
    assert str(tmp_path) not in message, "no folder paths in messages shown to users"


def test_reads_v061_spain_example(spain):
    assert len(spain.companies) == 3


def test_reads_v062(sa062):
    assert len(sa062.companies) == 1
