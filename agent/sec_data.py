"""Load a company's reported numbers from the SEC (EDGAR XBRL API).

Every US-listed company files its 10-K with the SEC. The SEC publishes the
numbers in those filings as structured data ("company facts"). This module
downloads them once, keeps a local copy in data/, and returns yearly values.
"""

from __future__ import annotations

import json
import os
import time
from datetime import date
from pathlib import Path

import requests

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}"

CACHE_DIR = Path(__file__).resolve().parent.parent / "data"
CACHE_HOURS = 24
ANNUAL_FORMS = {"10-K"}


class SecError(RuntimeError):
    """Readable error for the user (shown in the terminal and in the web app)."""


def _headers() -> dict:
    agent = os.environ.get("SEC_USER_AGENT")
    if not agent:
        raise SecError(
            'The SEC asks every request for a name and e-mail. Set it once in the terminal:\n'
            '  export SEC_USER_AGENT="Your Name your@email.com"'
        )
    return {"User-Agent": agent}


def _get_json(url: str, cache_name: str | None = None) -> dict:
    """Download JSON, with a local cache so we do not ask the SEC twice a day."""
    if cache_name:
        path = CACHE_DIR / cache_name
        if path.exists() and time.time() - path.stat().st_mtime < CACHE_HOURS * 3600:
            return json.loads(path.read_text())
    resp = requests.get(url, headers=_headers(), timeout=60)
    if resp.status_code == 404:
        raise SecError(f"The SEC has no data at {url}")
    resp.raise_for_status()
    data = resp.json()
    if cache_name:
        CACHE_DIR.mkdir(exist_ok=True)
        (CACHE_DIR / cache_name).write_text(json.dumps(data))
    time.sleep(0.15)  # the SEC allows at most 10 requests per second
    return data


def lookup_company(ticker: str) -> tuple[int, str]:
    """Ticker (e.g. 'TGT') -> (CIK number, company name)."""
    ticker = ticker.strip().upper()
    for entry in _get_json(TICKERS_URL, "company_tickers.json").values():
        if entry["ticker"].upper() == ticker:
            return int(entry["cik_str"]), entry["title"]
    raise SecError(
        f"Ticker {ticker} was not found at the SEC. Only companies listed in the US file with the SEC."
    )


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


class Facts:
    """All reported XBRL facts of one company, with helpers to read yearly values."""

    def __init__(self, raw: dict):
        self.raw = raw
        self.name = raw.get("entityName", "")
        # facts["us-gaap"], facts["dei"], and the company's own namespace (e.g. "tgt")
        self.namespaces: dict = raw.get("facts", {})

    @classmethod
    def load(cls, cik: int) -> "Facts":
        return cls(_get_json(FACTS_URL.format(cik=cik), f"facts_{cik}.json"))

    def _entries(self, tag: str, unit: str):
        for ns in self.namespaces.values():
            if tag in ns:
                yield from ns[tag]["units"].get(unit, [])

    def has(self, tag: str) -> bool:
        return any(tag in ns for ns in self.namespaces.values())

    def duration(self, tag: str, unit: str = "USD") -> dict[str, float]:
        """Values for a full fiscal year (income statement, cash flow). Key = fiscal year end date."""
        values = {}
        entries = [e for e in self._entries(tag, unit)
                   if e.get("form") in ANNUAL_FORMS and "start" in e and 350 <= _days(e["start"], e["end"]) <= 380]
        for e in sorted(entries, key=lambda e: e.get("filed", "")):
            values[e["end"]] = e["val"]  # the most recent filing wins (restatements)
        return values

    def instant(self, tag: str, unit: str = "USD") -> dict[str, float]:
        """Values at a balance sheet date. Key = date."""
        values = {}
        entries = [e for e in self._entries(tag, unit) if e.get("form") in ANNUAL_FORMS and "start" not in e]
        for e in sorted(entries, key=lambda e: e.get("filed", "")):
            values[e["end"]] = e["val"]
        return values

    def find_value(self, end: str, value: float, tolerance: float = 0.5e6) -> list[str]:
        """Which reported items show exactly this value at this date? (Helps to map a line.)"""
        found = set()
        for ns_name, ns in self.namespaces.items():
            for tag, content in ns.items():
                for entries in content["units"].values():
                    for e in entries:
                        if e.get("end") == end and e.get("form") in ANNUAL_FORMS and abs(abs(e["val"]) - abs(value)) <= tolerance:
                            found.add(f"{ns_name}:{tag}")
        return sorted(found)


def fiscal_year_label(end: str) -> str:
    """Retailers end their year in late Jan/early Feb: the year ending 2026-01-31 is FY2025."""
    d = date.fromisoformat(end)
    return f"FY{d.year - 1 if d.month <= 3 else d.year}"


def latest_10k_document(cik: int) -> tuple[str, str] | None:
    """URL and date of the newest 10-K main document (used for the MD&A text)."""
    subs = _get_json(SUBMISSIONS_URL.format(cik=cik), f"submissions_{cik}.json")
    recent = subs.get("filings", {}).get("recent", {})
    for form, acc, doc, filed in zip(recent.get("form", []), recent.get("accessionNumber", []),
                                     recent.get("primaryDocument", []), recent.get("filingDate", [])):
        if form == "10-K":
            return ARCHIVE_URL.format(cik=cik, acc=acc.replace("-", ""), doc=doc), filed
    return None


def download_text(url: str) -> str:
    resp = requests.get(url, headers=_headers(), timeout=60)
    resp.raise_for_status()
    return resp.text
