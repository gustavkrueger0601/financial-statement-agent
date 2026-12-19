"""Evaluate the agent on many companies with fixed pass criteria.

    python evaluate.py            -> the 70 development companies (used to find and fix errors)
    python evaluate.py --test     -> the 30 test companies (only for the final measurement)
    python evaluate.py --fresh    -> 100 new S&P 500 companies, drawn after the first test (second, larger
                                     final measurement; never used to change the agent)

A company passes when all four core criteria hold:
  1. Balance sheet balances (total assets = total liabilities + equity)
  2. Ending cash ties to the balance sheet, or the gap is restricted cash
     (the cash flow total is the SEC item that includes restricted cash, and it is higher)
  3. Retained earnings roll-forward works
  4. No unexplained "other" line on the income statement is larger than 5% of net sales
     (a derived line counts as explained when a reported total, such as total operating expenses, contains it)
"Numbers reconcile" means criteria 1-3 hold: the statements tie out, even if some detail sits in an "other" line.

Rules for the fresh set, fixed before it was run:
  - Drawn at random (seed 2028) from S&P 500 companies outside Financials, Real Estate and Utilities that were
    not in the first 100, in proportion to sector size (tests/eval_companies_fresh.csv).
  - A company is excluded, and listed as excluded, only when the SEC has fewer than two annual 10-K years for it
    (for example a new spin-off). Every other error counts as a failure.
Results go to output/eval_<set>.csv and output/eval_<set>.txt.
"""
import csv
import sys
import time
from pathlib import Path

from agent.checks import run_checks
from agent.mapping import build_model
from agent.sec_data import Facts, SecError, lookup_company

ROOT = Path(__file__).resolve().parent
TOL = 1.0
DERIVED_LIMIT = 0.05


def evaluate(ticker):
    cik, name = lookup_company(ticker)
    m = build_model(Facts.load(cik), ticker, cik, name)
    checks = {c.name: c for c in run_checks(m)}
    sales = m.income.get("net_sales").values
    res = {"ticker": ticker, "company": name, "years": f"{m.year_labels[0]}-{m.year_labels[-1]}"}

    def ok(name):
        c = checks.get(name)
        return c is not None and all(d is not None and abs(d) <= TOL for d in c.differences)

    res["balance_sheet"] = ok("Balance sheet balances")
    res["cash"] = checks["Ending cash ties to the balance sheet"].status == "OK"
    res["retained_earnings"] = ok("Retained earnings roll-forward")
    worst = 0.0
    for line in m.income.lines:
        if line.kind == "plug" and line.key in {"other_op", "other_nonop", "other_below"} and not line.confirmed:
            for v, s in zip(line.values, sales):
                if v is not None and s:
                    worst = max(worst, abs(v) / abs(s))
    res["derived_max_pct"] = round(worst * 100, 1)
    res["derived"] = worst <= DERIVED_LIMIT
    missing = [k for k in ("net_sales", "net_income") if None in m.income.get(k).values]
    missing += [k for k in ("total_assets", "equity") if None in m.balance.get(k).values]
    missing += [k for k in ("cfo",) if None in m.cash.get(k).values]
    res["missing"] = ";".join(missing)
    res["passed"] = all(res[k] for k in ("balance_sheet", "cash", "retained_earnings", "derived")) and not missing
    res["review"] = "; ".join(f"{c.name} {[None if d is None else round(d) for d in c.differences]}"
                              for c in checks.values() if c.status != "OK")
    return res


def main():
    which = "fresh" if "--fresh" in sys.argv else "test" if "--test" in sys.argv else "dev"
    source = "eval_companies_fresh.csv" if which == "fresh" else "eval_companies.csv"
    with open(ROOT / "tests" / source) as f:
        companies = [r for r in csv.DictReader(f) if r["set"] == which]
    if which != "dev":
        print(f"Final measurement on {len(companies)} {which} companies. "
              "Do not change the agent based on these results.\n")
    results = []
    for i, row in enumerate(companies, 1):
        t0 = time.time()
        try:
            r = evaluate(row["ticker"])
        except SecError as e:
            sys.exit(str(e))
        except ValueError as e:
            if "Not enough annual" not in str(e):
                raise
            r = {"ticker": row["ticker"], "company": "", "passed": False, "excluded": True,
                 "review": "EXCLUDED: fewer than two annual 10-K years at the SEC"}
        except Exception as e:  # keep going, record the error
            r = {"ticker": row["ticker"], "company": "", "passed": False, "review": f"ERROR {type(e).__name__}: {e}"}
        r["sector"] = row["sector"]
        r["reconciles"] = bool(r.get("balance_sheet") and r.get("cash") and r.get("retained_earnings"))
        results.append(r)
        status = "EXCLUDED" if r.get("excluded") else "PASS" if r["passed"] else \
            "RECONCILES" if r["reconciles"] else "FAIL"
        print(f"[{i:>3}/{len(companies)}] {row['ticker']:<6} {status:<10} ({time.time() - t0:.1f}s)")
    out = ROOT / "output"
    out.mkdir(exist_ok=True)
    fields = ["ticker", "company", "sector", "years", "passed", "reconciles", "balance_sheet", "cash", "retained_earnings",
              "derived", "derived_max_pct", "missing", "review"]
    with open(out / f"eval_{which}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)
    excluded = [r["ticker"] for r in results if r.get("excluded")]
    counted = [r for r in results if not r.get("excluded")]
    n = len(counted)
    lines = [f"{which.upper()} set: {n} companies counted"
             + (f" ({len(excluded)} excluded, fewer than two 10-K years: {', '.join(excluded)})" if excluded else ""),
             f"  Numbers reconcile (checks 1-3):  {sum(r['reconciles'] for r in counted)} of {n}",
             f"  Pass all core checks (1-4):      {sum(r['passed'] for r in counted)} of {n}"]
    for k in ("balance_sheet", "cash", "retained_earnings", "derived"):
        lines.append(f"  {k:<18} {sum(bool(r.get(k)) for r in counted)} of {n}")
    errors = [r["ticker"] for r in results if str(r.get("review", "")).startswith("ERROR")]
    if errors:
        lines.append(f"  errors: {', '.join(errors)}")
    summary = "\n".join(lines)
    (out / f"eval_{which}.txt").write_text(summary + "\n")
    print("\n" + summary + f"\n\nDetails: output/eval_{which}.csv")


if __name__ == "__main__":
    main()
