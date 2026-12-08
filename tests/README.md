# Regression Tests for FiLaby v0.62

This folder contains automated tests for the C1 rule and other v0.62 specification changes.

## Test Workbooks

The following test workbooks should be added to this folder:
- Supplement workbook 1 (from user)
- Supplement workbook 2 (from user)

## Running Tests

To run the tests:

```bash
python -m pytest test_c1_rule.py -v
```

## Expected Results

The supplement workbooks should produce the following results according to the brief:
- [To be filled in with expected values from the supplement README]

## Test Coverage

The tests verify:
1. C1 identification logic (D-155 c)
2. Only C1 positions are tested for break-even stake test
3. Non-C1 positions have outcome "not tested"
4. B4 calculation uses only C1's counterparty_tax
5. Country page shares are calculated over tested loans only
