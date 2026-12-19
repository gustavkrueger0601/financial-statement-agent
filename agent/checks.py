"""Accounting checks an auditor would run before trusting the numbers."""

from __future__ import annotations

from dataclasses import dataclass

from .mapping import Model

TOLERANCE = 1.0  # $ millions (rounding in the filings)


@dataclass
class Check:
    name: str
    explanation: str
    differences: list  # per year, oldest first ($ millions, None = not checkable)
    status: str  # "OK" | "Review" | "Missing data"
    warn_only: bool = False


def _status(diffs, warn_only=False, tolerance=TOLERANCE):
    if all(d is None for d in diffs):
        return "Missing data"
    if all(d is None or abs(d) <= tolerance for d in diffs):
        return "OK"
    return "Review"


def _diff(a, b):
    return [None if x is None or y is None else x - y for x, y in zip(a, b)]


def run_checks(m: Model) -> list[Check]:
    inc, bal, ret, cf = m.income, m.balance, m.retained, m.cash
    v = lambda st, key: st.get(key).values  # noqa: E731
    checks: list[Check] = []

    # 1. Balance sheet balances
    diffs = _diff(v(bal, "total_assets"), [None if a is None or b is None else a + b
                                          for a, b in zip(v(bal, "total_liabilities"), v(bal, "equity"))])
    checks.append(Check("Balance sheet balances",
                        "Total assets = total liabilities + shareholders' equity", diffs, _status(diffs)))

    # 2. Reported totals agree with each other
    diffs = _diff(v(bal, "total_assets"), v(bal, "le"))
    checks.append(Check("Total assets = total liabilities and equity (as reported)",
                        "Both totals come straight from the 10-K and must be equal", diffs, _status(diffs)))

    # 3. Cash on the cash flow statement ties to the balance sheet
    diffs = _diff(v(cf, "cash_end"), v(bal, "cash"))
    st = _status(diffs)
    text = ("Cash, end of year (cash flows) - cash and cash equivalents (balance sheet). "
            "A difference is often restricted cash, which some companies include in the cash flow total.")
    cf_tag, bs_tag = cf.get("cash_end").source, bal.get("cash").source
    if st == "Review" and "RestrictedCash" in cf_tag and "RestrictedCash" not in bs_tag and \
            all(d is None or d >= -TOLERANCE for d in diffs):
        st = "OK"
        text = ("The cash flow total includes restricted cash (its SEC item says so) and the balance sheet line "
                "does not; the difference is that restricted cash.")
    checks.append(Check("Ending cash ties to the balance sheet", text, diffs, st, warn_only=True))

    # 4. Retained earnings roll-forward
    rf = [None if any(x is None for x in t) else t[0] + t[1] + t[2] + t[3] - t[4]
          for t in zip(v(ret, "re_begin"), v(ret, "re_ni"), v(ret, "re_div"), v(ret, "re_other"), v(ret, "re_end"))]
    checks.append(Check("Retained earnings roll-forward",
                        "Beginning + net income - dividends - other changes = ending retained earnings", rf, _status(rf)))

    # 5. Other changes in retained earnings vs. share repurchases in cash
    # Only where repurchases are charged to retained earnings (Target). Companies that keep repurchased
    # shares as treasury stock (Home Depot) show no retained earnings change, so the check does not apply there.
    diffs = []
    for other, bb in zip(v(ret, "re_other"), v(cf, "buyback")):
        if other is None or bb is None or abs(other) < 0.05 * abs(bb) or (abs(other) < 1 and abs(bb) < 1):
            diffs.append(None)
        else:
            diffs.append(other - bb)
    if all(d is None for d in diffs):
        checks.append(Check("Other retained earnings changes vs. share repurchases",
                            "Not applicable: repurchases are not charged to retained earnings "
                            "(they are kept as treasury stock).", diffs, "OK", warn_only=True))
    else:
        checks.append(Check("Other retained earnings changes vs. share repurchases",
                            "Repurchases are often charged partly to retained earnings; a large gap deserves a look "
                            "in the statement of shareholders' equity.", diffs, _status(diffs, tolerance=250),
                            warn_only=True))

    # 6. Dividends declared vs. paid
    diffs = _diff(v(ret, "re_div"), v(cf, "div_paid"))
    checks.append(Check("Dividends declared vs. dividends paid",
                        "Small timing differences are normal (dividend declared in Q4, paid in Q1)",
                        diffs, _status(diffs, tolerance=max([abs(x) * 0.1 for x in v(cf, "div_paid") if x] or [1])),
                        warn_only=True))

    # 7. Items the model had to derive (not reported line by line)
    for st_obj in (inc,):
        for line in st_obj.lines:
            if line.kind == "plug" and line.key in {"other_op", "other_nonop", "other_below"}:
                if line.confirmed:
                    checks.append(Check(f"Derived line: {line.label}",
                                        f"Not a separate line in the filing, but contained in a reported total "
                                        f"({line.confirmed}).", line.values, "OK", warn_only=True))
                else:
                    checks.append(Check(f"Derived line: {line.label}",
                                        "This amount is not a reported line and no reported total explains it; it "
                                        "closes the gap to a reported subtotal. Check the 10-K to see what it contains.",
                                        line.values, "Review", warn_only=True))

    # 8. Completeness
    missing = []
    for st_obj in (inc, bal, ret, cf):
        for line in st_obj.lines:
            if line.kind != "header" and any(x is None for x in line.values) and line.key not in {"re_begin", "cash_begin"}:
                missing.append(f"{st_obj.title}: {line.label}")
    if missing:
        checks.append(Check("Missing values", "; ".join(missing), [None] * len(m.year_ends), "Missing data", True))
    return checks
