"""Analyst notes: an AI model explains the biggest changes, using the 10-K's own MD&A.

The numbers are computed in Python. The model only reads them and the
management discussion text, and writes a short memo. Every explanation must
come from the MD&A, so it can be checked against the filing.
"""

from __future__ import annotations

import html
import os
import re

import requests

from .checks import Check
from .mapping import Model
from .sec_data import download_text, latest_10k_document

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-sonnet-5-5"
MDA_CHARS = 120000  # Target's MD&A runs past 30,000 characters; the results discussion came after the cut

MDA_START = re.compile(r"management[’'`]?s?\s+discussion\s+and\s+analysis", re.I)
MDA_END = re.compile(r"quantitative\s+and\s+qualitative\s+disclosures?\s+about\s+market\s+risk", re.I)


def ratios(m: Model) -> dict[str, list]:
    v = lambda st, k: st.get(k).values  # noqa: E731
    inc, bal = m.income, m.balance
    n = len(m.year_ends)

    def div(a, b):
        return [None if x is None or not y else x / y for x, y in zip(a, b)]

    def avg(key, prior_key):
        vals = v(bal, key)
        prev = [m.prior_balance.get(prior_key)] + vals[:-1]
        return [None if a is None or b is None else (a + b) / 2 for a, b in zip(vals, prev)]

    return {
        "Current ratio": div(v(bal, "tca"), v(bal, "tcl")),
        "Debt ratio": div(v(bal, "total_liabilities"), v(bal, "total_assets")),
        "Debt-to-equity": div(v(bal, "total_liabilities"), v(bal, "equity")),
        "Gross margin": div(v(inc, "gross_margin"), v(inc, "net_sales")),
        "Profit margin": div(v(inc, "net_income"), v(inc, "net_sales")),
        "Return on assets": div(v(inc, "net_income"), avg("total_assets", "total_assets")),
        "Inventory turnover": div(v(inc, "cost_of_sales"), avg("inventory", "inventory")),
        "EPS (basic)": v(inc, "eps"),
    } if n else {}


def _fmt(x, pct=False):
    if x is None:
        return "n/a"
    return f"{x:.1%}" if pct else f"{x:,.2f}" if abs(x) < 20 else f"{x:,.0f}"


def numbers_table(m: Model) -> str:
    rows = ["Line | " + " | ".join(m.year_labels)]
    for st in (m.income, m.balance, m.cash):
        rows.append(f"-- {st.title} ($ millions) --")
        for line in st.lines:
            if line.kind != "header":
                rows.append(f"{line.label} | " + " | ".join(_fmt(x) for x in line.values))
    rows.append("-- Change vs. prior year (%) --")
    for st, key in ((m.income, "net_sales"), (m.income, "operating_income"), (m.income, "net_income"), (m.cash, "cfo")):
        try:
            line = st.get(key)
        except StopIteration:
            continue
        v = line.values
        ch = [None] + [None if (a in (None, 0) or b is None) else (b - a) / abs(a) for a, b in zip(v, v[1:])]
        rows.append(f"{line.label} | " + " | ".join(_fmt(x, True) for x in ch))
    rows.append("-- Ratios --")
    for name, vals in ratios(m).items():
        pct = name in {"Debt ratio", "Gross margin", "Profit margin", "Return on assets"}
        rows.append(f"{name} | " + " | ".join(_fmt(x, pct) for x in vals))
    return "\n".join(rows)


def mda_text(cik: int) -> tuple[str, str]:
    """Return (MD&A excerpt, filing date) from the latest 10-K, or ("", "") if not found."""
    found = latest_10k_document(cik)
    if not found:
        return "", ""
    url, filed = found
    raw = download_text(url)
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text)
    # The heading also appears in the table of contents; take the occurrence followed by the longest section.
    best = ""
    for start in MDA_START.finditer(text):
        end = MDA_END.search(text, start.end())
        section = text[start.start(): end.start() if end else start.start() + MDA_CHARS]
        if len(section) > len(best):
            best = section
    return best[:MDA_CHARS], filed


def write_memo(m: Model, checks: list[Check]) -> str | None:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    mda, filed = mda_text(m.cik)
    check_lines = "\n".join(f"- {c.name}: {c.status}" for c in checks)
    prompt = f"""You are a financial analyst writing a short internal memo on {m.name} ({m.ticker}).

Numbers ($ millions unless stated, oldest year first). They were computed from the company's 10-K filings
and are correct; do not recalculate or invent other figures:
{numbers_table(m)}

Accounting checks run on the data:
{check_lines}

Management's discussion and analysis (MD&A) from the latest 10-K (filed {filed or 'unknown'}), excerpt:
\"\"\"{mda or 'not available'}\"\"\"

Write the memo in plain English, about 300 words, with these sections:
1. Overview (two sentences on the trend in sales and profit)
2. Profitability (biggest changes in margins and why)
3. Balance sheet and liquidity
4. Cash flow and use of cash (capex, dividends, buybacks, debt)
5. Points to verify (anything unusual, including checks marked Review)

Rules: use only numbers from the table. When you describe a change, compare the latest year with the year
before it; mention older years only as extra context. If you say how many years in a row something rose or
fell, count it from the "Change vs. prior year" rows. Give a reason for a change only if the MD&A states it, and name it
as management's explanation ("management attributes ... to ..."). If the MD&A does not explain a change, say so.
No investment recommendation. No headings other than the five section names."""
    resp = requests.post(
        API_URL,
        headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL), "max_tokens": 6000,
              "messages": [{"role": "user", "content": prompt}]},
        timeout=120,
    )
    if resp.status_code != 200:
        return f"(AI notes could not be created: {resp.status_code} {resp.text[:300]})"
    data = resp.json()
    text = "".join(part.get("text", "") for part in data.get("content", []) if part.get("type") == "text")
    if data.get("stop_reason") == "max_tokens":
        text += "\n\n*(The notes were cut off at the length limit.)*"
    return text
