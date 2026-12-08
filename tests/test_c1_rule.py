#!/usr/bin/env python3
"""Regression tests for C1 rule (D-152, D-155 c)."""

import sys
from pathlib import Path

# Add the engine directory to the path
sys.path.insert(0, str(Path(__file__).parent.parent / 'scratchpad' / 'engine'))

from company import read_company


def test_c1_identification():
    """Test that C1 is correctly identified by name on Entities first, then fallback to largest loan."""
    # This test will be implemented once supplement workbooks are available
    # Expected: C1 should be identified by name on Entities sheet
    # If no match, fallback to largest loan from abroad, then largest loan
    pass


def test_non_c1_not_tested():
    """Test that non-C1 loans have outcome 'not tested'."""
    # This test will be implemented once supplement workbooks are available
    # Expected: Non-C1 loans should have outcome="not tested" and lender_tax_basis="not tested: only C1's loan is tested"
    pass


def test_country_page_shares():
    """Test that country page shares are calculated over tested loans only."""
    # This test will be implemented once supplement workbooks are available
    # Expected: Shares should be 0.738/0.098/0.164 for Spain, tested share 0.953
    pass


if __name__ == '__main__':
    # Run tests
    test_c1_identification()
    test_non_c1_not_tested()
    test_country_page_shares()
    print("Tests passed (placeholder - supplement workbooks needed)")
