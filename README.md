# Financial Statement Analysis Agent

For my Financial Accounting class (ACCT 2001, Brooklyn College) I built a five-year analysis of Target Corporation in Excel: the four financial statements from Target's 10-K filings, horizontal and vertical analysis, eight ratios and charts. Typing the numbers in by hand took most of the time.

This tool does the same analysis for any US-listed company in about a minute. Type a ticker and it:

1. downloads five years of 10-K data from the SEC (EDGAR XBRL company facts),
2. builds the income statement, balance sheet, statement of retained earnings and cash flow statement in the layout of my class project,
3. writes an Excel workbook where reported numbers are inputs and every subtotal, change and ratio is a live formula,
4. runs accounting checks: the balance sheet balances, ending cash ties to the balance sheet, the retained earnings roll-forward works, dividends declared vs. paid,
5. optionally asks an AI model to write short analyst notes. The model gets the computed numbers and the MD&A section of the latest 10-K, and may only give reasons that management itself gives.

## How I checked it

My Target workbook is the answer key. Run on Target's live SEC data, the tool's workbook matches mine in all 943 numeric cells: every line of the four statements, the horizontal and vertical analysis and all eight ratios. `tests/test_target.py` repeats the comparison offline.

Getting there took two fixes that show why the mapping matters. Target reported interest expense as `InterestExpense` through FY2021 and as `InterestExpenseNonoperating` afterwards, so the tool now fills missing years from the next candidate tag. And the XBRL tag `Cash` held only $250–350 million of cash on hand; the balance sheet line is `CashCashEquivalentsAndShortTermInvestments`.

## Testing on 200 companies

One company is not enough, so I tested the tool on S&P 500 companies (outside banks, insurers, REITs and utilities) with fixed pass criteria, written down before each run:

1. the balance sheet balances,
2. ending cash ties to the balance sheet (or the gap is restricted cash),
3. the retained earnings roll-forward works,
4. no unexplained "other" line on the income statement is larger than 5% of sales.

"Numbers reconcile" means 1–3 hold. 4 is a stricter check on how much detail the tool can map.

| Round | Companies | Numbers reconcile | All four checks |
|---|---|---|---|
| Development (used to find and fix errors) | 70 | 69 | 54 (up from 12 before the fixes) |
| First test (not used for fixes) | 30 | 25 | 16 |
| Final test, new random draw (not used for fixes) | 100 | **93** | 71 |

The gap between the development and test rounds is expected: the rules were tuned on the first 70. That is why the reported number comes from companies the tool had never seen. The agent was not changed between the two test rounds. In the first test round, ExxonMobil's ticker pointed to a new holding company with no 10-K yet and counted as a failure.

Typical reasons a company still fails: company-specific items such as excise taxes or restructuring charges that land in an "other" line (the tool flags these for review), and a few cash or balance-sheet gaps. Results per company are in `evaluation/`; `python evaluate.py --fresh` repeats the final test.

## Mapping decisions

Companies report the same line under different XBRL names. Target, for example, reports net sales as `RevenueFromContractWithCustomerExcludingAssessedTax` since the ASC 606 revenue standard, not as `Revenues`. For each line the tool tries a list of candidate tags. Where several could fit (depreciation on the income statement, interest, other income), it picks the one that reconciles to the subtotal the company reported. Lines that companies split in many different ways, such as "other current assets", are derived from reported totals, so each statement still adds up to the company's own figures. The **Sources** sheet lists the tag or derivation behind every line.

## Limits

- Only companies that file a 10-K with the SEC. Foreign companies that file a 20-F (IFRS) and companies like Volkswagen that do not report to the SEC are not covered yet.
- Banks and insurers do not split current and noncurrent items, so the current ratio is not meaningful for them.
- The AI notes are a draft for a human to review, not investment advice.

## Run it

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export SEC_USER_AGENT="Your Name your@email.com"   # the SEC asks every request for a contact
export ANTHROPIC_API_KEY="..."                    # optional, for the analyst notes

python run.py TGT          # Excel file in output/
python run.py COST --map   # also print the SEC item behind every line
streamlit run app.py       # web app in the browser
python tests/test_target.py   # offline test against the Target workbook
```

## Files

| File | What it does |
|---|---|
| `agent/sec_data.py` | Downloads and caches SEC data, reads annual values |
| `agent/mapping.py` | Maps SEC items to the lines of the four statements |
| `agent/checks.py` | Accounting checks |
| `agent/excel_builder.py` | Writes the Excel workbook with formulas and charts |
| `agent/commentary.py` | Ratios, MD&A extraction and AI analyst notes |
| `run.py` / `app.py` | Terminal version / web app |
| `evaluate.py` | Runs the multi-company test with fixed pass criteria |
| `tests/` | Offline Target test and the company lists for each test round |
| `evaluation/` | Results of each test round, per company |
