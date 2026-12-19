"""Offline test data: Target's numbers from Gustav's ACCT 2001 workbook, shaped like the SEC API.

This lets the agent be tested without internet access. The real run downloads
the same kind of data from data.sec.gov.
"""

from datetime import date, timedelta

ENDS = ["2021-01-30", "2022-01-29", "2023-01-28", "2024-02-03", "2025-02-01", "2026-01-31"]  # FY2020..FY2025
M = 1_000_000

# Values from Gustav's Excel (FY2021..FY2025); FY2020 only where needed
EXCEL = {
    "net_sales": [106005, 109120, 107412, 106566, 104780],
    "cost_of_sales": [74963, 82306, 77828, 76502, 75511],
    "sga": [19752, 20581, 21462, 21969, 21535],
    "da": [2344, 2385, 2415, 2529, 2617],
    "interest": [421, 478, 502, 411, 445],
    "other_income": [382, 48, 92, 106, 95],
    "tax": [1961, 638, 1159, 1170, 1062],
    "shares": [488.1, 462.1, 461.5, 460.4, 454.1],
    "cash": [5911, 2229, 3805, 4762, 5488],
    "inventory": [13902, 13499, 11886, 12740, 12304],
    "other_ca": [1760, 2118, 1807, 1952, 2213],
    "ppe": [28181, 31512, 33096, 33022, 33749],
    "other_nca": [4057, 3977, 4762, 5293, 5736],
    "ap": [15478, 13487, 12098, 13053, 12622],
    "other_cl": [6269, 6013, 7206, 7746, 8608],
    "ltd": [13549, 16009, 14922, 14304, 14326],
    "other_ncl": [5688, 6594, 7698, 8000, 7769],
    "other_equity": [5907, 6227, 6339, 6576, 6868],
    "dividends_declared": [1655, 1931, 2050, 2080, 2095],
    "re_other": [-7196, -2764, 0, -1014, -403],
    "cf_da": [2642, 2700, 2801, 2981, 3134],
    "cf_wc": [-963, -1462, 1682, 295, -277],
    "capex": [3544, 5528, 4806, 2891, 3727],
    "other_inv": [390, 24, 46, 31, 78],
    "debt_issued": [1972, 2625, 0, 741, 1984],
    "debt_repaid": [1147, 163, 147, 1139, 1643],
    "div_paid": [1548, 1836, 2011, 2046, 2053],
    "buyback": [7188, 2646, 0, 1007, 408],
    "other_fin": [-160, -176, -127, -99, -67],
}
PRIOR = {"cash": 8511, "retained": 8825, "net_income": 4368}


def derived():
    e = EXCEL
    out = {}
    out["gross"] = [a - b for a, b in zip(e["net_sales"], e["cost_of_sales"])]
    out["op"] = [g - s - d for g, s, d in zip(out["gross"], e["sga"], e["da"])]
    out["pretax"] = [o - i + x for o, i, x in zip(out["op"], e["interest"], e["other_income"])]
    out["ni"] = [p - t for p, t in zip(out["pretax"], e["tax"])]
    re_, prev = [], PRIOR["retained"]
    for ni, dv, oth in zip(out["ni"], e["dividends_declared"], e["re_other"]):
        prev = prev + ni - dv + oth
        re_.append(prev)
    out["re"] = re_
    out["tca"] = [a + b + c for a, b, c in zip(e["cash"], e["inventory"], e["other_ca"])]
    out["ta"] = [a + b + c for a, b, c in zip(out["tca"], e["ppe"], e["other_nca"])]
    out["tcl"] = [a + b for a, b in zip(e["ap"], e["other_cl"])]
    out["tl"] = [a + b + c for a, b, c in zip(out["tcl"], e["ltd"], e["other_ncl"])]
    out["eq"] = [a + b for a, b in zip(e["other_equity"], re_)]
    out["cfo"] = [n + d + w for n, d, w in zip(out["ni"], e["cf_da"], e["cf_wc"])]
    out["cfi"] = [-c + o for c, o in zip(e["capex"], e["other_inv"])]
    out["cff"] = [i - r - d - b + o for i, r, d, b, o in zip(e["debt_issued"], e["debt_repaid"], e["div_paid"],
                                                           e["buyback"], e["other_fin"])]
    return out


def _dur(values, prior=None, filed="2026-03-12"):
    entries = []
    ends = ENDS[1:]
    vals = list(values)
    if prior is not None:
        ends, vals = ENDS, [prior] + vals
    for end, v in zip(ends, vals):
        start = (date.fromisoformat(ENDS[ENDS.index(end) - 1]) + timedelta(days=1)).isoformat() if end != ENDS[0] \
            else "2020-02-02"
        entries.append({"start": start, "end": end, "val": v * M, "form": "10-K", "fy": 2025, "fp": "FY", "filed": filed})
    return entries


def _inst(values, prior=None, filed="2026-03-12"):
    entries = []
    ends, vals = ENDS[1:], list(values)
    if prior is not None:
        ends, vals = ENDS, [prior] + vals
    for end, v in zip(ends, vals):
        entries.append({"end": end, "val": v * M, "form": "10-K", "fy": 2025, "fp": "FY", "filed": filed})
    return entries


def companyfacts():
    e, d = EXCEL, derived()
    usd = lambda entries: {"units": {"USD": entries}}  # noqa: E731
    g = {
        "RevenueFromContractWithCustomerExcludingAssessedTax": usd(_dur(e["net_sales"])),
        "Revenues": usd(_dur([67390, 69865, 73301, 72596, 72618])[:0]),  # old tag, no recent data
        "CostOfGoodsAndServicesSold": usd(_dur(e["cost_of_sales"])),
        "SellingGeneralAndAdministrativeExpense": usd(_dur(e["sga"])),
        "DepreciationAndAmortization": usd(_dur(e["da"])),
        "DepreciationDepletionAndAmortization": usd(_dur(e["cf_da"])),
        "OperatingIncomeLoss": usd(_dur(d["op"])),
        "InterestIncomeExpenseNonoperatingNet": usd(_dur([-x for x in e["interest"]])),
        "OtherNonoperatingIncomeExpense": usd(_dur(e["other_income"])),
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": usd(_dur(d["pretax"])),
        "IncomeTaxExpenseBenefit": usd(_dur(e["tax"])),
        "NetIncomeLoss": usd(_dur(d["ni"], prior=PRIOR["net_income"])),
        "WeightedAverageNumberOfSharesOutstandingBasic": {"units": {"shares": _dur(e["shares"])}},
        "CashAndCashEquivalentsAtCarryingValue": usd(_inst(e["cash"], prior=PRIOR["cash"])),
        "InventoryNet": usd(_inst(e["inventory"])),
        "AssetsCurrent": usd(_inst(d["tca"])),
        "PropertyPlantAndEquipmentNet": usd(_inst(e["ppe"])),
        "Assets": usd(_inst(d["ta"])),
        "AccountsPayableCurrent": usd(_inst(e["ap"])),
        "LiabilitiesCurrent": usd(_inst(d["tcl"])),
        "LongTermDebtAndCapitalLeaseObligations": usd(_inst(e["ltd"])),
        "StockholdersEquity": usd(_inst(d["eq"])),
        "LiabilitiesAndStockholdersEquity": usd(_inst([a + b for a, b in zip(d["tl"], d["eq"])])),
        "RetainedEarningsAccumulatedDeficit": usd(_inst(d["re"], prior=PRIOR["retained"])),
        "DividendsCommonStock": usd(_dur(e["dividends_declared"])),
        "NetCashProvidedByUsedInOperatingActivities": usd(_dur(d["cfo"])),
        "PaymentsToAcquirePropertyPlantAndEquipment": usd(_dur(e["capex"])),
        "NetCashProvidedByUsedInInvestingActivities": usd(_dur(d["cfi"])),
        "ProceedsFromIssuanceOfLongTermDebt": usd(_dur(e["debt_issued"])),
        "RepaymentsOfLongTermDebt": usd(_dur(e["debt_repaid"])),
        "PaymentsOfDividendsCommonStock": usd(_dur(e["div_paid"])),
        "PaymentsForRepurchaseOfCommonStock": usd(_dur(e["buyback"])),
        "NetCashProvidedByUsedInFinancingActivities": usd(_dur(d["cff"])),
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents": usd(_inst(e["cash"], prior=PRIOR["cash"])),
    }
    # "Liabilities" (total liabilities) is left out on purpose: the agent must derive it from the other totals
    return {"cik": 27419, "entityName": "TARGET CORP", "facts": {"us-gaap": g}}
