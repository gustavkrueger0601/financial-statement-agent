"""Run the financial statement analysis from the terminal.

    python run.py TGT            -> Excel file in output/
    python run.py TGT --no-ai    -> without the AI analyst notes
    python run.py TGT --map      -> also show which SEC item was used for every line
"""
import sys

from agent.pipeline import analyze
from agent.sec_data import SecError


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit("Usage: python run.py TICKER   (e.g. python run.py TGT)")
    ticker = args[0]
    try:
        model, checks, memo, path = analyze(ticker, with_memo="--no-ai" not in sys.argv)
    except SecError as e:
        sys.exit(str(e))

    print(f"\n{model.name} ({model.ticker}), fiscal years {model.year_labels[0]}–{model.year_labels[-1]}\n")
    inc = model.income
    for key in ("net_sales", "gross_margin", "operating_income", "net_income"):
        line = inc.get(key)
        print(f"  {line.label:<22}" + "".join(f"{v:>12,.0f}" if v is not None else f"{'n/a':>12}" for v in line.values))
    print("\nChecks:")
    for c in checks:
        print(f"  [{c.status:^12}] {c.name}")
    if "--map" in sys.argv:
        print("\nSources:")
        for st in (model.income, model.balance, model.retained, model.cash):
            for line in st.lines:
                if line.kind != "header":
                    print(f"  {st.title:<18} {line.label:<52} {line.source}")
    if memo:
        print("\nAnalyst notes:\n" + memo)
    elif "--no-ai" not in sys.argv:
        print("\n(No AI notes: set ANTHROPIC_API_KEY to add them.)")
    for note in model.notes:
        print("Note:", note)
    print(f"\nExcel file: {path}")


if __name__ == "__main__":
    main()
