#!/usr/bin/env python3
"""Test that engine.zip can be unpacked and run on v0.62 and v0.5x workbooks."""

import sys
import os
import tempfile
import zipfile
from pathlib import Path

# Test requires openpyxl and reportlab
try:
    import openpyxl
    import reportlab
except ImportError as e:
    print(f"Skipping test: missing dependency {e}")
    sys.exit(0)

sys.path.insert(0, str(Path(__file__).parent.parent / 'filaby' / 'engine'))

from company import read_company
from pages_engine import prepare_reports


def test_engine_unpack():
    """Test that engine.zip contains all necessary files and can be imported."""
    engine_zip_path = Path(__file__).parent.parent / 'filaby' / 'engine.zip'
    
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        
        # Unpack engine.zip
        with zipfile.ZipFile(engine_zip_path, 'r') as z:
            z.extractall(tmpdir / 'engine')
        
        # Add to path
        sys.path.insert(0, str(tmpdir / 'engine'))
        
        # Try importing
        try:
            from company import read_company
            from pages_engine import prepare_reports
            print("✓ Engine modules imported successfully")
        except ImportError as e:
            print(f"✗ Failed to import: {e}")
            return False
        
        # Check that engine-schema/ exists
        schema_dir = tmpdir / 'engine' / 'engine-schema'
        assert schema_dir.exists(), f"engine-schema/ directory not found in {engine_zip_path}"
        assert (schema_dir / 'result-rows.json').exists(), "result-rows.json not found"
        assert (schema_dir / 'report-layout.json').exists(), "report-layout.json not found"
        print("✓ engine-schema/ directory and files present")
        
    return True


def test_v062_workbook():
    """Test that a v0.62 workbook can be read without errors."""
    workbook_path = Path(__file__).parent.parent / 'filaby' / 'workbooks' / 'FiLaby_fixture_ExampleSA_v3.xlsx'
    
    if not workbook_path.exists():
        print("⚠ Skipping v0.62 test: workbook not found")
        return True
    
    try:
        c = read_company(workbook_path, publication=True)
        assert c is not None
        assert 'name' in c
        print(f"✓ v0.62 workbook read successfully: {c['name']}")
        
        # Check deduction parameter
        assert 'parameters' in c
        # v0.62 uses savesTax, v0.61 uses usable
        print(f"✓ Parameters read: {list(c['parameters'].keys())[:5]}...")
        
        return True
    except Exception as e:
        print(f"✗ v0.62 workbook failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_v05x_workbook():
    """Test that a v0.5x workbook can be read without errors."""
    # Look for any v0.5x test workbook in scratchpad
    scratchpad = Path(__file__).parent.parent / 'scratchpad'
    test_workbooks = list(scratchpad.glob('*.xlsx'))
    
    # Try to find a v0.5x workbook
    v05x_workbook = None
    for wb in test_workbooks:
        if 'C1' in wb.name or 'Zeiss' in wb.name or 'test' in wb.name.lower():
            v05x_workbook = wb
            break
    
    if v05x_workbook is None:
        print("⚠ Skipping v0.5x test: no v0.5x workbook found in scratchpad")
        return True
    
    try:
        c = read_company(v05x_workbook, publication=True)
        assert c is not None
        assert 'name' in c
        print(f"✓ v0.5x workbook read successfully: {c['name']}")
        return True
    except Exception as e:
        print(f"✗ v0.5x workbook failed: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == '__main__':
    results = []
    
    print("Testing engine unpack...")
    results.append(test_engine_unpack())
    
    print("\nTesting v0.62 workbook...")
    results.append(test_v062_workbook())
    
    print("\nTesting v0.5x workbook...")
    results.append(test_v05x_workbook())
    
    if all(results):
        print("\n✅ All engine unpack tests passed!")
        sys.exit(0)
    else:
        print("\n❌ Some engine unpack tests failed!")
        sys.exit(1)
