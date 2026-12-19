"""Offline test: does the agent rebuild Gustav's Target workbook exactly?"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.checks import run_checks
from agent.excel_builder import build_workbook
from agent.mapping import build_model
from agent.sec_data import Facts
from tests.target_fixture import EXCEL, companyfacts, derived


def close(a, b, tol=0.6):
    return a is not None and abs(a - b) <= tol


def main(out="tests/Target_offline_test.xlsx"):
    facts = Facts(companyfacts())
    m = build_model(facts, "TGT", 27419, "TARGET CORP")
    d = derived()
    expect = {
        ("income", "net_sales"): EXCEL["net_sales"], ("income", "cost_of_sales"): EXCEL["cost_of_sales"],
        ("income", "gross_margin"): d["gross"], ("income", "sga"): EXCEL["sga"], ("income", "da"): EXCEL["da"],
        ("income", "operating_income"): d["op"], ("income", "interest"): EXCEL["interest"],
        ("income", "other_income"): EXCEL["other_income"], ("income", "pretax"): d["pretax"],
        ("income", "tax"): EXCEL["tax"], ("income", "net_income"): d["ni"], ("income", "shares"): EXCEL["shares"],
        ("balance", "cash"): EXCEL["cash"], ("balance", "inventory"): EXCEL["inventory"],
        ("balance", "other_ca"): EXCEL["other_ca"], ("balance", "ppe"): EXCEL["ppe"],
        ("balance", "other_nca"): EXCEL["other_nca"], ("balance", "ap"): EXCEL["ap"],
        ("balance", "other_cl"): EXCEL["other_cl"], ("balance", "ltd"): EXCEL["ltd"],
        ("balance", "other_ncl"): EXCEL["other_ncl"], ("balance", "total_liabilities"): d["tl"],
        ("balance", "other_equity"): EXCEL["other_equity"], ("balance", "retained"): d["re"],
        ("retained", "re_div"): [-x for x in EXCEL["dividends_declared"]], ("retained", "re_other"): EXCEL["re_other"],
        ("cash", "cf_da"): EXCEL["cf_da"], ("cash", "cf_wc"): EXCEL["cf_wc"], ("cash", "cfo"): d["cfo"],
        ("cash", "capex"): [-x for x in EXCEL["capex"]], ("cash", "other_inv"): EXCEL["other_inv"],
        ("cash", "debt_repaid"): [-x for x in EXCEL["debt_repaid"]], ("cash", "div_paid"): [-x for x in EXCEL["div_paid"]],
        ("cash", "buyback"): [-x for x in EXCEL["buyback"]], ("cash", "other_fin"): EXCEL["other_fin"],
        ("cash", "cash_end"): EXCEL["cash"],
    }
    bad = 0
    for (st, key), want in expect.items():
        got = getattr(m, st).get(key).values
        ok = all(close(g, w) for g, w in zip(got, want))
        if not ok:
            bad += 1
            print(f"MISMATCH {st}.{key}: got {got} want {want}")
    keys = [l.key for l in m.income.lines]
    print("Income statement lines:", keys)
    print("Year labels:", m.year_labels)
    checks = run_checks(m)
    for c in checks:
        print(f"  [{c.status}] {c.name}: {c.differences}")
    build_workbook(m, checks, out, memo="Test memo line 1\nTest memo line 2")
    print("mismatches:", bad, "->", out)
    return bad


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
