# FiLaby regression tests

```
pip install -r tests/filaby/requirements.txt
python tools/build_filaby.py                          # after every engine change: rebuild generated files
python -m pytest tests/filaby -q                      # tests on filaby/engine/
FILABY_ENGINE=zip python -m pytest tests/filaby -q    # the same on filaby/engine.zip
python tools/build_filaby.py --check                  # generated files up to date?
```

GitHub Actions runs all three on every push and pull request (`.github/workflows/filaby.yml`). Its deploy job stays off until the repository owner switches Pages to "GitHub Actions" (see the comment at the top of the workflow).

## What is tested

| File | What |
|:--|:--|
| `test_numbers.py` | Our results A1 to D5 against `fixtures/expected.json` (method specification D-150 to D-155, course calculator v1.1.1); C1 by name first, then fallback (D-155 c); only C1 tested (D-152) |
| `test_company_document.py` | Company documents: about-this-document sentence, In short, section 1 rows, per euro of earnings, section 2 (L1 only), section 3, purpose and maturity paragraphs, appendix, wording (D-154), EPS ≤ 0 and the validity screen (D-153). Targets from the reference documents |
| `test_country.py` | Spain country page: share of loans tested, outcome shares, tax collected abroad, funding found |
| `test_build.py` | `engine.zip` equals `filaby/engine/`; generated files equal a fresh build; no undefined names (pyflakes); LF line endings; no company names in the engine; no student workbooks in the repository; site title |
| `test_gaps.py` | D-159 (interest from a stated rate, before swaps) and D-160 (gaps): no "Unavailable" or placeholder on any page of any fixture; positions that ended before 2025 not listed; "not known" totals; "none known" stands alone |
| `test_update10_ranges.py` | D-182: values known only as ranges and a country other than Spain: the domestic line (loans only, amount owed, currency), the per-loan row with a range (sublabel, {low, high}, result from the test, hatched-band sentence), the rate ladder from τ_I and Shared inputs |
| `test_update11_print.py` | D-183: reference type sizes in the PDFs; no workbook sources in the PDFs or on the web pages; page counts of the Spain example |
| `test_update12_gap_words.py` | D-160, D-184: no catch-all words ("Unavailable", "Unrecorded", ...) and no gap word inside an amount on any page of any fixture; stake not found; empty cell "not entered"; country cards "none known". Two local checks (FILABY_TEAM_DIR): the same on real workbooks, and no "not entered" left before publication |
| `test_update13_note_wording.py` | D-185: the note under section 1 of the country page in full (Spain), no engine sentences on any country page, the "Not in the totals" line, no empty take-aways, the company card for a partial total |
| `test_update14_markers.py` | D-186: markers on values students must correct (not entered; not found where the item must exist), none on optional items; draft PDF with markers and notes, published PDF with neither; teams get both PDFs; the example only the published one; the web switch |
| `test_update15_pilot_font.py` | D-168, D-188: the pilot header on every PDF and the web page, the pilot sentence on every page, IBM Plex Serif in both font folders with its licence, charts in the page font |
| `test_update16_final.py` | D-189: short names, one decimal in every year, not-found terms per position, totals "not known", full stops and labels, a unit with every amount, a purpose in a year without a rise, the hatched range band in the PDF |
| `test_versions.py` | Template v0.62 and v0.61 are read; v0.5, v0.52 and v0.54 are rejected with a clear message |
| `test_team_local.py` | Local only, from 13 December, with the teams' v0.62 workbooks: `FILABY_TEAM_DIR=<folder with "Company workbooks/" and "Committee workbooks/">`. Skipped in CI. Never commit these files |

## TODO.txt

`TODO.txt` lists tests for agreed behaviour that is not implemented yet. They are expected to fail (strict xfail). When a change makes one pass, pytest fails with `XPASS(strict)`: delete its line from `TODO.txt` in the same commit. From then on the test guards the fix.

Rules:

- Do not change a test, `expected.json` or a fixture to make it pass. If a target looks wrong, stop and report it; the course team decides.
- Never add a line to `TODO.txt` for a test that passed before.
- Never edit `engine.zip`, `report-data.js`, `checker-data.js` or `pdf/` by hand; run `python tools/build_filaby.py`.

## Fixtures

All invented. Added 13 December 2026 (update 12): `..._germany_gaps.xlsx` (germany_ranges with the parent's stake NOT_FOUND and the interest on P2 and P3 left empty). Added 13 December 2026: `..._germany_ranges.xlsx` (D-182: Example S.A. moved to Germany, tax saving 30 per 100, stake 45%; the lender's tax known only as a range, as in D-156; a loan from the parent and a deposit in Germany). Added 9 December 2026: `..._rate_before_swaps.xlsx` (D-159), `..._country_not_stated_rate.xlsx` (D-157 with an estimated interest), `..._deposits_gaps.xlsx` (D-160: a deposit in France without reported interest, a loan to the parent repaid in 2023). Added 8 December 2026: `FiLaby_workbook_v0.62_ExampleSA_lender_lines_combined.xlsx` (D-156: the lender's interest income and participation income shown only with other income, no financial debt), `FiLaby_workbook_v0.62_ExampleSA_country_not_stated.xlsx` (D-157: lender not named, country not stated, accounts not found), `FiLaby_fixture_EjemploLogistica_largest_loan_domestic.xlsx` (D-158: the domestic loan of EUR 700 million is L1; the test covers L2, the loan from abroad). Earlier: `FiLaby_workbook_v0.54_ExampleSA.xlsx` (Example S.A. in the old template v0.54, for the rejection test), `FiLaby_workbook_v0.62_ExampleSA_recalculated.xlsx` (Example S.A. in template v0.62), `..._loss.xlsx` (the same with a loss in 2025: EPS −0.20, net income −68 million), `test_C1_not_named_ExampleSA.xlsx` and `test_C1_names_smaller_loan_Logistica.xlsx` (Entities C1 changed). The Spain example itself is `filaby/workbooks/`.
