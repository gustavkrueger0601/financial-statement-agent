"""One function that runs the whole analysis for a ticker."""
from __future__ import annotations

import os
from pathlib import Path

from .checks import run_checks
from .commentary import write_memo
from .excel_builder import build_workbook
from .mapping import build_model
from .sec_data import Facts, lookup_company

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"


def analyze(ticker: str, with_memo: bool = True, facts: Facts | None = None):
    """Ticker -> (model, checks, memo or None, path of the Excel file)."""
    if facts is None and os.environ.get("FA_OFFLINE_TEST") and ticker.upper() == "TGT":
        from tests.target_fixture import companyfacts  # offline test data from the ACCT 2001 workbook
        facts = Facts(companyfacts())
    cik, name = lookup_company(ticker) if facts is None else (facts.raw.get("cik", 0), facts.name)
    facts = facts or Facts.load(cik)
    model = build_model(facts, ticker, cik, name)
    checks = run_checks(model)
    memo = write_memo(model, checks) if with_memo else None
    OUTPUT_DIR.mkdir(exist_ok=True)
    path = OUTPUT_DIR / f"{model.ticker}_Financial_Statement_Analysis.xlsx"
    build_workbook(model, checks, str(path), memo)
    if memo:
        (OUTPUT_DIR / f"{model.ticker}_Analyst_Notes.md").write_text(memo)
    return model, checks, memo, path
