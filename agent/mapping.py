"""Turn reported SEC facts into the four financial statements of the ACCT 2001 model.

Each line of a statement can be reported under different names ("tags").
For every line we list candidate tags with their sign, and pick the one that
fits best. Lines that companies report in many different ways are not mapped
one by one; they are derived from reported subtotals ("other ..." lines), so
every statement still adds up to the totals the company reported.

The choices here are accounting judgment. The Sources sheet of the Excel file
shows which tag was used for every line, so every number can be traced.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .sec_data import Facts, fiscal_year_label

MILLION = 1e6
YEARS = 5


@dataclass
class Line:
    key: str
    label: str
    values: list  # oldest year first, in $ millions (None = not reported)
    source: str = ""  # SEC tag or how the line was derived
    kind: str = "input"  # "input" | "plug" | "total"
    formula: str = ""  # for the Excel file, e.g. "{net_sales}-{cost_of_sales}"
    bold: bool = False
    confirmed: str = ""  # for derived lines: the reported total that confirms the amount


@dataclass
class Statement:
    title: str
    vertical_base: str  # key of the line used for vertical analysis
    vertical_label: str
    lines: list[Line] = field(default_factory=list)

    def get(self, key: str) -> Line:
        return next(l for l in self.lines if l.key == key)


@dataclass
class Model:
    ticker: str
    name: str
    cik: int
    year_ends: list[str]  # oldest first
    year_labels: list[str]
    prior_year_end: str | None
    income: Statement
    balance: Statement
    retained: Statement
    cash: Statement
    prior_balance: dict  # key -> value at the year end before the first year (for averages)
    notes: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ helpers

def _pick(get, candidates, ends, target=None):
    """Choose the candidate tag that covers the most years (and best matches target, if given).

    candidates: list of (tag, sign). get(tag) -> {end: value}
    target: optional function(values_list) -> residual list, used when several tags exist.
    Returns (values in $m oldest first, tag or "").
    """
    best = (None, -1, float("inf"), "")
    for tag, sign in candidates:
        data = get(tag)
        vals = [sign * data[e] / MILLION if e in data else None for e in ends]
        coverage = sum(v is not None for v in vals)
        if coverage == 0:
            continue
        residual = 0.0
        if target is not None:
            residual = sum(abs(r) for r in target(vals) if r is not None)
        better = coverage > best[1] or (coverage == best[1] and residual < best[2] - 0.5)
        if better:
            best = (vals, coverage, residual, tag)
    if best[0] is None:
        return [None] * len(ends), ""
    vals, tag = list(best[0]), best[3]
    # Companies switch tags over time (e.g. Target: InterestExpense until FY2021, InterestExpenseNonoperating
    # afterwards). Fill missing years from the other candidates, in list order.
    filled = []
    for t, sign in candidates:
        if t == tag or None not in vals:
            continue
        data = get(t)
        for i, e in enumerate(ends):
            if vals[i] is None and e in data:
                vals[i] = sign * data[e] / MILLION
                if t not in filled:
                    filled.append(t)
    return vals, tag + (f" (missing years from {', '.join(filled)})" if filled else "")


def _sub(*parts):
    """a - b - c ... per year; None if any part is missing."""
    out = []
    for vals in zip(*parts):
        out.append(None if any(v is None for v in vals) else vals[0] - sum(vals[1:]))
    return out


def _add(*parts):
    out = []
    for vals in zip(*parts):
        out.append(None if any(v is None for v in vals) else sum(vals))
    return out


def _zero_if_none(vals):
    return [0.0 if v is None else v for v in vals]


def _all_zero(vals):
    return all(v is None or abs(v) < 0.5 for v in vals)


# --------------------------------------------------------------- tag lists

REVENUE = [("RevenueFromContractWithCustomerExcludingAssessedTax", 1), ("Revenues", 1),
           ("SalesRevenueNet", 1), ("RevenueFromContractWithCustomerIncludingAssessedTax", 1),
           ("SalesRevenueGoodsNet", 1)]
COST_OF_SALES = [("CostOfGoodsAndServicesSold", 1), ("CostOfRevenue", 1), ("CostOfGoodsSold", 1),
                 ("CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization", 1)]
SGA = [("SellingGeneralAndAdministrativeExpense", 1)]
SELLING = [("SellingAndMarketingExpense", 1), ("SellingExpense", 1), ("MarketingAndAdvertisingExpense", 1)]
GENERAL_ADMIN = [("GeneralAndAdministrativeExpense", 1)]
RND = [("ResearchAndDevelopmentExpense", 1), ("ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost", 1),
       ("ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost", 1)]
COSTS_TOTAL = [("CostsAndExpenses", 1), ("OperatingCostsAndExpenses", 1)]
OPEX_TOTAL = [("OperatingExpenses", 1)]
DA_INCOME = [("DepreciationAndAmortization", 1), ("DepreciationDepletionAndAmortization", 1),
             ("DepreciationAmortizationAndAccretionNet", 1), ("OtherDepreciationAndAmortization", 1)]
OPERATING_INCOME = [("OperatingIncomeLoss", 1)]
INTEREST = [("InterestIncomeExpenseNonoperatingNet", -1), ("InterestExpenseNonoperating", 1),
            ("InterestExpense", 1), ("InterestAndDebtExpense", 1), ("InterestIncomeExpenseNet", -1),
            ("InterestExpenseDebt", 1)]
OTHER_INCOME = [("OtherNonoperatingIncomeExpense", 1)]
# Not "NonoperatingIncomeExpense": many companies (e.g. Home Depot) include interest in it, which would count it twice.
PRETAX = [("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", 1),
          ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments", 1)]
# Not "...BeforeIncomeTaxesDomestic" alone: that is only the US part (McDonald's, Oracle). Domestic + Foreign is used
# as a fallback below.
TAX = [("IncomeTaxExpenseBenefit", 1)]
NET_INCOME = [("NetIncomeLoss", 1), ("ProfitLoss", 1), ("NetIncomeLossAvailableToCommonStockholdersBasic", 1)]
SHARES = [("WeightedAverageNumberOfSharesOutstandingBasic", 1)]

CASH = [("CashAndCashEquivalentsAtCarryingValue", 1), ("CashCashEquivalentsAndShortTermInvestments", 1),
        ("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", 1)]
# Not "Cash": many companies use it for a small component (cash on hand), not the balance sheet line.
INVENTORY = [("InventoryNet", 1), ("InventoryFinishedGoodsNetOfReserves", 1), ("InventoryGross", 1)]
CURRENT_ASSETS = [("AssetsCurrent", 1)]
PPE = [("PropertyPlantAndEquipmentNet", 1),
       ("PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization", 1)]
ASSETS = [("Assets", 1)]
ACCOUNTS_PAYABLE = [("AccountsPayableCurrent", 1), ("AccountsPayableTradeCurrent", 1),
                    ("AccountsPayableAndAccruedLiabilitiesCurrent", 1)]
CURRENT_LIABILITIES = [("LiabilitiesCurrent", 1)]
LONG_TERM_DEBT = [("LongTermDebtAndCapitalLeaseObligations", 1), ("LongTermDebtNoncurrent", 1),
                  ("LongTermDebtAndFinanceLeasesNoncurrent", 1), ("LongTermDebtAndCapitalLeaseObligationsNoncurrent", 1)]
LIABILITIES = [("Liabilities", 1)]
EQUITY = [("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", 1), ("StockholdersEquity", 1)]
# Total equity including noncontrolling interests, so that liabilities + equity = total assets.
LIAB_AND_EQUITY = [("LiabilitiesAndStockholdersEquity", 1)]
RETAINED = [("RetainedEarningsAccumulatedDeficit", 1)]
DIVIDENDS_DECLARED = [("DividendsCommonStock", -1), ("DividendsCommonStockCash", -1), ("Dividends", -1)]

DA_CASH = [("DepreciationDepletionAndAmortization", 1), ("DepreciationAmortizationAndAccretionNet", 1),
           ("DepreciationAndAmortization", 1)]
CFO = [("NetCashProvidedByUsedInOperatingActivities", 1),
       ("NetCashProvidedByUsedInOperatingActivitiesContinuingOperations", 1)]
CAPEX = [("PaymentsToAcquirePropertyPlantAndEquipment", -1), ("PaymentsToAcquireProductiveAssets", -1)]
CFI = [("NetCashProvidedByUsedInInvestingActivities", 1),
       ("NetCashProvidedByUsedInInvestingActivitiesContinuingOperations", 1)]
DEBT_ISSUED = [("ProceedsFromIssuanceOfLongTermDebt", 1), ("ProceedsFromIssuanceOfDebt", 1),
               ("ProceedsFromIssuanceOfSeniorLongTermDebt", 1)]
DEBT_REPAID = [("RepaymentsOfLongTermDebt", -1), ("RepaymentsOfDebt", -1),
               ("RepaymentsOfLongTermDebtAndCapitalSecurities", -1), ("RepaymentsOfSeniorDebt", -1)]
DIVIDENDS_PAID = [("PaymentsOfDividendsCommonStock", -1), ("PaymentsOfDividends", -1)]
BUYBACKS = [("PaymentsForRepurchaseOfCommonStock", -1)]
CFF = [("NetCashProvidedByUsedInFinancingActivities", 1),
       ("NetCashProvidedByUsedInFinancingActivitiesContinuingOperations", 1)]
CASH_FLOW_CASH = [("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", 1),
                  ("CashAndCashEquivalentsAtCarryingValue", 1)]


# ------------------------------------------------------------------- build

def build_model(facts: Facts, ticker: str, cik: int, name: str) -> Model:
    notes: list[str] = []
    dur = facts.duration
    inst = facts.instant

    # Fiscal years: the last five years with a reported net income
    ni_any = {}
    for tag, _ in NET_INCOME:
        ni_any.update(dur(tag))
    all_ends = sorted(ni_any)
    if len(all_ends) < 2:
        raise ValueError("Not enough annual (10-K) data reported for this company.")
    ends = all_ends[-YEARS:]
    prior_end = all_ends[-YEARS - 1] if len(all_ends) > YEARS else None
    # balance sheet dates can differ by a day or two from the income statement end
    labels = [fiscal_year_label(e) for e in ends]

    def pick_d(cands, target=None):
        return _pick(dur, cands, ends, target)

    def pick_i(cands, dates=None):
        return _pick(inst, cands, dates or ends)

    # ---------------------------------------------------- income statement
    sales, t_sales = pick_d(REVENUE)
    total_rev, t_total = _pick(dur, [("Revenues", 1)], ends)
    if t_total and None not in total_rev and t_sales != t_total and \
            all(t >= s - 0.5 for t, s in zip(total_rev, sales) if s is not None):
        # e.g. Walmart, Costco: total revenues include membership fees on top of net sales
        sales, t_sales = total_rev, t_total + " (total revenues incl. membership and other income)"
    n = len(ends)
    tol = [max(1.0, 0.005 * abs(x)) if x is not None else 1.0 for x in sales]

    def reconciles(a, b):
        pairs = [(x, y, t) for x, y, t in zip(a, b, tol) if x is not None and y is not None]
        return bool(pairs) and all(abs(x - y) <= t for x, y, t in pairs)

    cogs, t_cogs = pick_d(COST_OF_SALES)
    costs_total, t_ct = pick_d(COSTS_TOTAL)
    opex_total, t_ox = pick_d(OPEX_TOTAL)
    sga, t_sga = pick_d(SGA)
    if not t_sga:  # e.g. Adobe, Oracle report selling and G&A separately
        sell, t_sell = pick_d(SELLING)
        ga, t_ga = pick_d(GENERAL_ADMIN)
        if t_sell or t_ga:
            sga = _add(_zero_if_none(sell), _zero_if_none(ga))
            t_sga = " + ".join(t for t in (t_sell, t_ga) if t)
    sga = _zero_if_none(sga)
    rnd, t_rnd = pick_d(RND)
    rnd = _zero_if_none(rnd)
    op_rep, t_op = pick_d(OPERATING_INCOME)
    if not t_op and t_ct:  # no operating income reported (e.g. Bristol-Myers): net sales - total costs
        op_rep, t_op = _sub(sales, costs_total), f"Derived: net sales - {t_ct}"
    no_cogs = not t_cogs
    if no_cogs:
        cogs = [0.0] * n
    gross = _sub(sales, cogs)

    # D&A on the income statement: use the tag that makes operating income reconcile, or none.
    da_options = [("", 0)] + DA_INCOME
    best_da = ([0.0] * n, "", float("inf"))
    for tag, sign in da_options:
        vals = [0.0] * n if tag == "" else _pick(dur, [(tag, sign)], ends)[0]
        if tag and all(v is None for v in vals):
            continue
        vals = _zero_if_none(vals)
        resid = _sub(gross, sga, rnd, vals, op_rep)
        score = sum(abs(r) for r in resid if r is not None)
        if score < best_da[2] - 0.5:
            best_da = (vals, tag, score)
    da, t_da = best_da[0], best_da[1]
    other_op = _sub(gross, sga, rnd, da, op_rep) if t_op else [0.0] * n
    cogs_kind, cogs_confirmed = "input", ""
    if no_cogs and t_ct and reconciles(_sub(sales, costs_total), op_rep):
        # Company reports total costs and expenses, not cost of sales (UPS, FedEx, Comcast, Oracle ...)
        cogs = _zero_if_none(other_op)
        other_op = [0.0] * n
        gross = _sub(sales, cogs)
        t_cogs = f"Derived: {t_ct} - SG&A - R&D - D&A (company reports no cost of sales)"
        cogs_kind, cogs_confirmed = "plug", t_ct
        notes.append("The company reports total costs and expenses, not cost of sales. The cost line holds all "
                     "operating costs not shown separately, so gross margin is not comparable with retailers.")
    elif no_cogs:
        notes.append("No cost of sales reported (typical for banks and service companies); gross margin equals net sales.")
    other_op_confirmed = ""
    if not _all_zero(other_op):
        if t_ox and reconciles(_sub(gross, opex_total), op_rep):
            other_op_confirmed = t_ox
        elif t_ct and reconciles(_sub(sales, costs_total), op_rep):
            other_op_confirmed = t_ct
    operating = _sub(gross, sga, rnd, da, _zero_if_none(other_op))

    pretax_rep, t_pretax = pick_d(PRETAX)
    if not t_pretax:
        dom, t_dom = pick_d([("IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic", 1)])
        fgn, t_fgn = pick_d([("IncomeLossFromContinuingOperationsBeforeIncomeTaxesForeign", 1)])
        if t_dom and t_fgn:
            pretax_rep, t_pretax = _add(dom, fgn), f"{t_dom} + {t_fgn}"
    interest, t_int = pick_d(INTEREST, target=lambda v: _sub(operating, _zero_if_none(v), pretax_rep))
    interest = _zero_if_none(interest)
    other_inc, t_oth = pick_d(OTHER_INCOME,
                              target=lambda v: _sub(_add(operating, _zero_if_none(v)), interest, pretax_rep))
    if not t_oth and t_pretax:
        other_inc = _sub(pretax_rep, _sub(operating, interest))
        t_oth = f"Derived: {t_pretax} - operating income + interest (no separate line reported)"
    other_inc = _zero_if_none(other_inc)
    other_nonop = _sub(pretax_rep, _add(_sub(operating, interest), other_inc)) if t_pretax else [0.0] * n
    nonop_total, t_nt = pick_d([("NonoperatingIncomeExpense", 1)])
    other_nonop_confirmed = t_nt if t_nt and reconciles(_sub(pretax_rep, operating), nonop_total) else ""
    pretax = _add(_sub(operating, interest), other_inc, _zero_if_none(other_nonop))
    tax, t_tax = pick_d(TAX)
    tax = _zero_if_none(tax)
    ni_rep, t_ni = pick_d(NET_INCOME)
    # if the operating part is incomplete, fall back to reported totals
    pretax = [p if p is not None else (r if r is not None else (ni + t if ni is not None else None))
              for p, r, ni, t in zip(pretax, pretax_rep, ni_rep, tax)]
    other_below = _sub(ni_rep, _sub(pretax, tax))
    # what explains the items below income taxes? minority interests, discontinued operations, equity method
    nci, _ = pick_d([("NetIncomeLossAttributableToNoncontrollingInterest", -1)])
    profit, t_profit = pick_d([("ProfitLoss", 1)])
    if t_profit:  # ProfitLoss - NetIncomeLoss = minority interests
        nci = [(-(p - ni)) if p is not None and ni is not None else c for p, ni, c in zip(profit, ni_rep, nci)]
    disc, _ = pick_d([("IncomeLossFromDiscontinuedOperationsNetOfTax", 1),
                      ("IncomeLossFromDiscontinuedOperationsNetOfTaxAttributableToReportingEntity", 1)])
    equity_m, _ = pick_d([("IncomeLossFromEquityMethodInvestments", 1)])
    explained = [sum(x for x in (a, b) if x is not None) for a, b in zip(nci, disc)]
    other_below_confirmed = ""
    if reconciles(other_below, explained) or reconciles(other_below, _add(explained, _zero_if_none(equity_m))):
        other_below_confirmed = "minority interests / discontinued operations / equity-method income reported"
    shares, t_sh = _pick(lambda t: facts.duration(t, "shares"), SHARES, ends)

    inc = Statement("Income Statement", "net_sales", "% of net sales")
    L = inc.lines.append
    L(Line("net_sales", "Net sales", sales, t_sales))
    L(Line("cost_of_sales", "Cost of sales" if cogs_kind == "input" else "Cost of sales and other operating costs",
           cogs, t_cogs or "not reported", cogs_kind, confirmed=cogs_confirmed))
    L(Line("gross_margin", "Gross margin", gross, "Net sales - Cost of sales", "total", "{net_sales}-{cost_of_sales}", True))
    L(Line("sga", "Selling, general and administrative expenses", sga, t_sga or "not reported"))
    if t_rnd:
        L(Line("rnd", "Research and development", rnd, t_rnd))
    if t_da:
        L(Line("da", "Depreciation and amortization", da, t_da))
    if not _all_zero(other_op):
        src = f"Derived: Gross margin - SG&A - R&D - D&A - operating income ({t_op})"
        if other_op_confirmed:
            src += f"; included in reported total {other_op_confirmed}"
        L(Line("other_op", "Other operating expenses (income), net", _zero_if_none(other_op), src, "plug",
               confirmed=other_op_confirmed))
    op_formula = "{gross_margin}-{sga}" + ("-{rnd}" if t_rnd else "") + ("-{da}" if t_da else "") + \
        ("-{other_op}" if not _all_zero(other_op) else "")
    L(Line("operating_income", "Operating income", operating, t_op or "Derived", "total", op_formula, True))
    L(Line("interest", "Interest expense, net", interest, t_int or "not reported"))
    L(Line("other_income", "Other income, net", other_inc, t_oth or "not reported"))
    pretax_formula = "{operating_income}-{interest}+{other_income}"
    if not _all_zero(other_nonop):
        src = f"Derived: reported income before taxes ({t_pretax}) - items above"
        if other_nonop_confirmed:
            src += f"; included in reported total {other_nonop_confirmed}"
        L(Line("other_nonop", "Other non-operating items, net", _zero_if_none(other_nonop), src, "plug",
               confirmed=other_nonop_confirmed))
        pretax_formula += "+{other_nonop}"
    L(Line("pretax", "Income before income taxes", pretax, t_pretax or "Derived", "total", pretax_formula, True))
    L(Line("tax", "Income tax expense", tax, t_tax))
    ni_formula = "{pretax}-{tax}"
    if not _all_zero(other_below):
        src = f"Derived: reported net income ({t_ni}) - items above"
        if other_below_confirmed:
            src += f"; explained by {other_below_confirmed}"
        L(Line("other_below", "Other items (e.g. discontinued operations, minority interests)",
               _zero_if_none(other_below), src, "plug", confirmed=other_below_confirmed))
        ni_formula += "+{other_below}"
    net_income = _add(_sub(pretax, tax), _zero_if_none(other_below))
    net_income = [x if x is not None else r for x, r in zip(net_income, ni_rep)]
    L(Line("net_income", "Net income", net_income, t_ni, "total", ni_formula, True))
    L(Line("shares", "Weighted average common shares outstanding (millions)", shares, t_sh))
    eps = [None if (n_ is None or not s_) else n_ / s_ for n_, s_ in zip(net_income, shares)]
    L(Line("eps", "Basic earnings per share", eps, "Net income / weighted average shares", "total", "{net_income}/{shares}"))

    # -------------------------------------------------------- balance sheet
    bs_dates = ends + ([prior_end] if prior_end else [])

    def bs(cands):
        vals, tag = pick_i(cands, bs_dates)
        return vals[:len(ends)], (vals[len(ends)] if prior_end else None), tag

    prior = {}
    cash_v, prior["cash"], t_cash = bs(CASH)
    inv_v, prior["inventory"], t_inv = bs(INVENTORY)
    inv_v = _zero_if_none(inv_v)
    tca_v, prior["tca"], t_tca = bs(CURRENT_ASSETS)
    ppe_v, prior["ppe"], t_ppe = bs(PPE)
    ta_v, prior["total_assets"], t_ta = bs(ASSETS)
    ap_v, prior["ap"], t_ap = bs(ACCOUNTS_PAYABLE)
    tcl_v, prior["tcl"], t_tcl = bs(CURRENT_LIABILITIES)
    ltd_v, prior["ltd"], t_ltd = bs(LONG_TERM_DEBT)
    ltd_v = _zero_if_none(ltd_v)
    eq_v, prior["equity"], t_eq = bs(EQUITY)
    # Per year: equity including noncontrolling interests where reported (Costco reported it only while it had them)
    incl = inst("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest")
    if incl:
        all_eq = eq_v + [prior["equity"]]
        all_eq = [incl[d] / MILLION if d in incl else x for d, x in zip(bs_dates, all_eq)]
        eq_v, prior["equity"] = all_eq[:len(ends)], (all_eq[len(ends)] if prior_end else None)
        t_eq = "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest where reported, else StockholdersEquity"
    le_v, prior["le"], t_le = bs(LIAB_AND_EQUITY)
    tl_v, prior["total_liabilities"], t_tl = bs(LIABILITIES)
    if not t_tl:
        tl_v = _sub(le_v, eq_v)
        t_tl = f"Derived: {t_le} - {t_eq} (company does not report total liabilities)"
    else:
        gap = _sub(le_v, _add(tl_v, eq_v))
        if any(g is not None and abs(g) > 0.5 for g in gap):
            # e.g. redeemable noncontrolling interests: reported between liabilities and equity
            tl_v = [l + g if g is not None and l is not None else l for l, g in zip(tl_v, gap)]
            t_tl = f"{t_tl} + temporary (mezzanine) equity, e.g. redeemable noncontrolling interests"
    re_v, prior["retained"], t_re = bs(RETAINED)

    if not t_tca:  # banks and insurers do not split current / noncurrent
        notes.append("No current/noncurrent split reported (typical for banks); current ratio is not meaningful.")
        tca_v = _add(cash_v, inv_v)
        tcl_v = _zero_if_none(ap_v)
    bal = Statement("Balance Sheet", "total_assets", "% of total assets")
    B = bal.lines.append
    B(Line("h_assets", "Assets", [None] * len(ends), "", "header", bold=True))
    B(Line("cash", "Cash and cash equivalents", cash_v, t_cash))
    B(Line("inventory", "Inventory", inv_v, t_inv or "not reported"))
    B(Line("other_ca", "Other current assets", _sub(tca_v, cash_v, inv_v),
           f"Derived: {t_tca} - cash - inventory", "plug"))
    B(Line("tca", "Total current assets", tca_v, t_tca, "total", "SUM({cash}:{other_ca})", True))
    B(Line("ppe", "Property and equipment, net", ppe_v, t_ppe))
    B(Line("other_nca", "Other noncurrent assets", _sub(ta_v, tca_v, ppe_v),
           f"Derived: {t_ta} - current assets - PP&E", "plug"))
    B(Line("total_assets", "Total assets", ta_v, t_ta, "total", "{tca}+{ppe}+{other_nca}", True))
    B(Line("h_liab", "Liabilities", [None] * len(ends), "", "header", bold=True))
    B(Line("ap", "Accounts payable", _zero_if_none(ap_v), t_ap))
    B(Line("other_cl", "Other current liabilities", _sub(tcl_v, _zero_if_none(ap_v)),
           f"Derived: {t_tcl} - accounts payable", "plug"))
    B(Line("tcl", "Total current liabilities", tcl_v, t_tcl, "total", "{ap}+{other_cl}", True))
    B(Line("ltd", "Long-term debt", ltd_v, t_ltd or "not reported"))
    B(Line("other_ncl", "Other noncurrent liabilities", _sub(tl_v, tcl_v, ltd_v),
           f"Derived: total liabilities - current liabilities - long-term debt", "plug"))
    B(Line("total_liabilities", "Total liabilities", tl_v, t_tl, "total", "{tcl}+{ltd}+{other_ncl}", True))
    B(Line("h_eq", "Shareholders' equity", [None] * len(ends), "", "header", bold=True))
    B(Line("other_equity", "Common stock and other equity", _sub(eq_v, re_v),
           f"Derived: {t_eq} - retained earnings (includes noncontrolling interests where reported)", "plug"))
    B(Line("retained", "Retained earnings", re_v, t_re, "total", "[RE.re_end]"))
    B(Line("equity", "Total shareholders' equity", eq_v, t_eq, "total", "SUM({other_equity}:{retained})", True))
    B(Line("le", "Total liabilities and shareholders' equity", le_v, t_le, "total",
           "{total_liabilities}+{equity}", True))

    # --------------------------------------------- statement of retained earnings
    re_begin = [prior.get("retained")] + re_v[:-1]
    div_decl, t_div = pick_d(DIVIDENDS_DECLARED)
    if None in div_decl:
        paid, t_paid = pick_d(DIVIDENDS_PAID)
        if t_paid:
            div_decl = [d if d is not None else p for d, p in zip(div_decl, paid)]
            t_div = (t_div + " (missing years: " if t_div else "Not reported; using ") + \
                f"dividends paid, {t_paid.split(' ')[0]}" + (")" if t_div else "")
    div_decl = _zero_if_none(div_decl)
    other_re = _sub(re_v, _add(_zero_if_none(re_begin), net_income, div_decl))
    ret = Statement("Retained Earnings", "re_end", "% of ending retained earnings")
    R = ret.lines.append
    R(Line("re_begin", "Retained earnings, beginning of year", re_begin, f"{t_re} at prior year end", "input",
           "PREV:{re_end}"))
    R(Line("re_ni", "Plus: Net income", net_income, "Income Statement", "total", "[IS.net_income]"))
    R(Line("re_div", "Less: Dividends declared", div_decl, t_div or "not reported"))
    R(Line("re_other", "Less: Other reductions (share repurchases)", other_re,
           f"Derived: reported retained earnings ({t_re}) - items above", "plug"))
    R(Line("re_end", "Retained earnings, end of year", re_v, t_re, "total", "SUM({re_begin}:{re_other})", True))

    # ------------------------------------------------------------- cash flows
    da_cf, t_dacf = pick_d(DA_CASH)
    da_cf = _zero_if_none(da_cf)
    cfo, t_cfo = pick_d(CFO)
    capex, t_capex = pick_d(CAPEX)
    capex = _zero_if_none(capex)
    cfi, t_cfi = pick_d(CFI)
    d_iss, t_iss = pick_d(DEBT_ISSUED)
    d_rep, t_rep = pick_d(DEBT_REPAID)
    div_paid, t_divp = pick_d(DIVIDENDS_PAID)
    buyback, t_bb = pick_d(BUYBACKS)
    d_iss, d_rep, div_paid, buyback = map(_zero_if_none, (d_iss, d_rep, div_paid, buyback))
    cff, t_cff = pick_d(CFF)
    cfcash_all, t_cfcash = pick_i(CASH_FLOW_CASH, bs_dates)
    cf_end = cfcash_all[:len(ends)]
    cf_begin = [cfcash_all[len(ends)] if prior_end else None] + cf_end[:-1]
    net_change = _add(cfo, cfi, cff)
    fx_other = _sub(cf_end, _add(_zero_if_none(cf_begin), net_change))
    if cf_begin[0] is None:
        fx_other[0] = 0.0
        notes.append("Cash at the start of the oldest year is not available; enter it in the Cash Flows sheet if needed.")

    cf = Statement("Cash Flows", "cfo", "% of operating cash flow")
    C = cf.lines.append
    C(Line("h_op", "Operating activities", [None] * len(ends), "", "header", bold=True))
    C(Line("cf_ni", "Net income", net_income, "Income Statement", "total", "[IS.net_income]"))
    C(Line("cf_da", "Depreciation and amortization", da_cf, t_dacf))
    C(Line("cf_wc", "Changes in operating accounts and other adjustments", _sub(cfo, net_income, da_cf),
           f"Derived: {t_cfo} - net income - D&A", "plug"))
    C(Line("cfo", "Net cash provided by operating activities", cfo, t_cfo, "total", "SUM({cf_ni}:{cf_wc})", True))
    C(Line("h_inv", "Investing activities", [None] * len(ends), "", "header", bold=True))
    C(Line("capex", "Purchases of property and equipment", capex, t_capex))
    C(Line("other_inv", "Other investing activities", _sub(cfi, capex), f"Derived: {t_cfi} - capex", "plug"))
    C(Line("cfi", "Net cash used in investing activities", cfi, t_cfi, "total", "SUM({capex}:{other_inv})", True))
    C(Line("h_fin", "Financing activities", [None] * len(ends), "", "header", bold=True))
    C(Line("debt_issued", "Issuance of long-term debt", d_iss, t_iss or "not reported"))
    C(Line("debt_repaid", "Repayment of long-term debt", d_rep, t_rep or "not reported"))
    C(Line("div_paid", "Dividends paid", div_paid, t_divp or "not reported"))
    C(Line("buyback", "Repurchase of stock", buyback, t_bb or "not reported"))
    C(Line("other_fin", "Other financing activities", _sub(cff, d_iss, d_rep, div_paid, buyback),
           f"Derived: {t_cff} - items above", "plug"))
    C(Line("cff", "Net cash used in financing activities", cff, t_cff, "total", "SUM({debt_issued}:{other_fin})", True))
    change_formula = "{cfo}+{cfi}+{cff}"
    if not _all_zero(fx_other):
        C(Line("fx", "Effect of exchange rates and other", _zero_if_none(fx_other),
               f"Derived: change in reported cash ({t_cfcash}) - activities", "plug"))
        change_formula += "+{fx}"
    C(Line("net_change", "Net increase (decrease) in cash", _add(net_change, _zero_if_none(fx_other)), "Derived",
           "total", change_formula, True))
    C(Line("cash_begin", "Cash, beginning of year", cf_begin, f"{t_cfcash} at prior year end", "input",
           "PREV:{cash_end}"))
    C(Line("cash_end", "Cash, end of year", cf_end, t_cfcash, "total", "{net_change}+{cash_begin}", True))

    return Model(ticker.upper(), name, cik, ends, labels, prior_end, inc, bal, ret, cf, prior, notes)
