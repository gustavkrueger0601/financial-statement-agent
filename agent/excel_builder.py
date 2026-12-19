"""Write the model to an Excel workbook laid out like the ACCT 2001 Target project.

Reported numbers are typed in (blue), everything else is an Excel formula,
so the workbook can be checked and changed by hand like the original.
"""

from __future__ import annotations

import re
from datetime import date

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .checks import Check
from .mapping import Model, Statement

ACCOUNTING = '_(\\$* #,##0_);_(\\$* \\(#,##0\\);_(\\$* "-"_);_(@_)'
PERCENT = '0.0%;\\(0.0%\\);"-"'
SHARES = '#,##0.0'
EPS = '_(\\$* #,##0.00_);_(\\$* \\(#,##0.00\\);_(\\$* "-"??_);_(@_)'
RATIO = '0.00'

BLUE = Font(color="0000FF")
PLUG = Font(color="7F7F7F", italic=True)
BOLD = Font(bold=True)
TITLE = Font(bold=True, size=14)
HEADER_FILL = PatternFill("solid", fgColor="D9E1F2")
TOP_LINE = Border(top=Side(style="thin"))
SHEET_KEYS = {"IS": "Income Statement", "BS": "Balance Sheet", "RE": "Retained Earnings", "CF": "Cash Flows"}
NO_VERTICAL = {"shares", "eps"}
FIRST_ROW = 8


class Layout:
    """Column positions for n years: amounts | change ($) | change (%) | vertical (%)."""

    def __init__(self, n: int):
        self.n = n
        self.amount = [2 + i for i in range(n)]  # newest year first
        start = 2 + n + 1
        self.chg = [start + i for i in range(n - 1)]
        start = self.chg[-1] + 2 if n > 1 else start
        self.pct = [start + i for i in range(n - 1)]
        start = self.pct[-1] + 2 if n > 1 else start
        self.vert = [start + i for i in range(n)]


def _col(i: int) -> str:
    return get_column_letter(i)


def _short(label: str) -> str:
    return "FY" + label[-2:]


def _write_statement(ws, m: Model, st: Statement, rows: dict, layout: Layout):
    n = layout.n
    labels_new_first = list(reversed(m.year_labels))
    ws["A1"], ws["A2"] = m.name, st.title
    ws["A1"].font, ws["A2"].font = TITLE, BOLD
    ws["A3"] = "($ in millions, except per-share data)" if st.title == "Income Statement" else "($ in millions)"
    ws.cell(5, layout.amount[0], "Amounts").font = BOLD
    if n > 1:
        ws.cell(5, layout.chg[0], "Horizontal analysis: change ($)").font = BOLD
        ws.cell(5, layout.pct[0], "Horizontal analysis: change (%)").font = BOLD
    ws.cell(5, layout.vert[0], f"Vertical analysis: {st.vertical_label}").font = BOLD
    ws.cell(6, 1, "Fiscal year")
    for i, lab in enumerate(labels_new_first):
        ws.cell(6, layout.amount[i], lab)
        ws.cell(6, layout.vert[i], lab)
    for i in range(n - 1):
        pair = f"{_short(labels_new_first[i])} vs {_short(labels_new_first[i + 1])}"
        ws.cell(6, layout.chg[i], pair)
        ws.cell(6, layout.pct[i], pair)
    for c in range(1, layout.vert[-1] + 1):
        cell = ws.cell(6, c)
        cell.font, cell.fill = BOLD, HEADER_FILL
        cell.alignment = Alignment(horizontal="center" if c > 1 else "left", wrap_text=True)

    base_row = rows[f"{_prefix(st)}.{st.vertical_base}"]
    for line in st.lines:
        r = rows[f"{_prefix(st)}.{line.key}"]
        a = ws.cell(r, 1, line.label)
        if line.bold:
            a.font = BOLD
        if line.kind == "header":
            continue
        fmt = SHARES if line.key == "shares" else EPS if line.key == "eps" else ACCOUNTING
        vals_new_first = list(reversed(line.values))
        for i in range(n):
            col = layout.amount[i]
            cell = ws.cell(r, col)
            formula = _formula(line, i, col, n, st, rows)
            if formula:
                cell.value = formula
            else:
                cell.value = vals_new_first[i]
                cell.font = PLUG if line.kind == "plug" else BLUE
            if line.bold:
                cell.font = Font(bold=True, color=cell.font.color)
                cell.border = TOP_LINE
            cell.number_format = fmt
        for i in range(n - 1):
            cur, prev = f"{_col(layout.amount[i])}{r}", f"{_col(layout.amount[i + 1])}{r}"
            c1 = ws.cell(r, layout.chg[i], f"={cur}-{prev}")
            c1.number_format = fmt if line.key != "eps" else EPS
            c2 = ws.cell(r, layout.pct[i], f'=IF({prev}=0,"n/a",({cur}-{prev})/ABS({prev}))')
            c2.number_format = PERCENT
        if line.key not in NO_VERTICAL:
            for i in range(n):
                colL = _col(layout.amount[i])
                v = ws.cell(r, layout.vert[i], f'=IF({colL}${base_row}=0,"n/a",{colL}{r}/{colL}${base_row})')
                v.number_format = PERCENT
    last = max(rows[f"{_prefix(st)}.{l.key}"] for l in st.lines)
    ws.cell(last + 2, 1, f"Source: {m.name} Form 10-K filings via SEC EDGAR (XBRL company facts), "
                         f"fiscal years {m.year_labels[0]}–{m.year_labels[-1]}").font = Font(italic=True, size=9)
    ws.cell(last + 3, 1, "Blue = reported in the 10-K · grey italic = derived from reported totals · black = formula").font = Font(italic=True, size=9)
    ws.column_dimensions["A"].width = 52
    for c in range(2, layout.vert[-1] + 1):
        ws.column_dimensions[_col(c)].width = 12.5
    ws.row_dimensions[6].height = 30
    ws.freeze_panes = "B7"


def _prefix(st: Statement) -> str:
    return {"Income Statement": "IS", "Balance Sheet": "BS", "Retained Earnings": "RE", "Cash Flows": "CF"}[st.title]


def _formula(line, i, col, n, st, rows):
    """Translate a template like '{gross_margin}-{sga}' or '[IS.net_income]' into an Excel formula."""
    tpl = line.formula
    if not tpl:
        return None
    if tpl.startswith("PREV:"):
        if i == n - 1:  # oldest year: keep the reported number
            return None
        key = tpl[5:].strip("{}")
        return f"={_col(col + 1)}{rows[f'{_prefix(st)}.{key}']}"
    if line.key == "eps":
        pass
    letter = _col(col)

    def same_sheet(mm):
        return f"{letter}{rows[f'{_prefix(st)}.{mm.group(1)}']}"

    def other_sheet(mm):
        sheet, key = mm.group(1), mm.group(2)
        return f"'{SHEET_KEYS[sheet]}'!{letter}{rows[f'{sheet}.{key}']}"

    out = re.sub(r"\[(\w\w)\.(\w+)\]", other_sheet, tpl)
    out = re.sub(r"\{(\w+)\}", same_sheet, out)
    if line.key == "eps":
        shares = out.split("/")[1]
        return f'=IF({shares}=0,"n/a",{out})'
    return "=" + out


def _assign_rows(m: Model) -> dict:
    rows = {}
    for st in (m.income, m.balance, m.retained, m.cash):
        r = FIRST_ROW
        for line in st.lines:
            if line.kind == "header" and r != FIRST_ROW:
                r += 1  # blank row before a section header
            rows[f"{_prefix(st)}.{line.key}"] = r
            r += 1
    return rows


def _ratios(wb, m: Model, rows: dict, layout: Layout):
    ws = wb.create_sheet("Ratios")
    ws["A1"], ws["A2"] = m.name, "Financial Statement Analysis Ratios"
    ws["A1"].font, ws["A2"].font = TITLE, BOLD
    head = ["Ratio", "Formula"] + list(reversed(m.year_labels))
    for c, h in enumerate(head, 1):
        cell = ws.cell(4, c, h)
        cell.font, cell.fill = BOLD, HEADER_FILL

    def ref(key, col_letter):
        sheet = key.split(".")[0]
        return f"'{SHEET_KEYS[sheet]}'!{col_letter}{rows[key]}"

    ratios = [
        ("Current ratio", "Current assets ÷ Current liabilities", lambda c, p: f"={ref('BS.tca', c)}/{ref('BS.tcl', c)}", RATIO),
        ("Debt ratio", "Total liabilities ÷ Total assets", lambda c, p: f"={ref('BS.total_liabilities', c)}/{ref('BS.total_assets', c)}", PERCENT),
        ("Debt-to-equity ratio", "Total liabilities ÷ Total equity", lambda c, p: f"={ref('BS.total_liabilities', c)}/{ref('BS.equity', c)}", RATIO),
        ("Gross margin ratio", "Gross margin ÷ Net sales", lambda c, p: f"={ref('IS.gross_margin', c)}/{ref('IS.net_sales', c)}", PERCENT),
        ("Profit margin", "Net income ÷ Net sales", lambda c, p: f"={ref('IS.net_income', c)}/{ref('IS.net_sales', c)}", PERCENT),
        ("Return on total assets", "Net income ÷ Average total assets",
         lambda c, p: None if p is None else f"={ref('IS.net_income', c)}/(({ref('BS.total_assets', c)}+{ref('BS.total_assets', p)})/2)", PERCENT),
        ("Inventory turnover", "Cost of sales ÷ Average inventory",
         lambda c, p: None if p is None else f"=IF(({ref('BS.inventory', c)}+{ref('BS.inventory', p)})=0,\"n/a\",{ref('IS.cost_of_sales', c)}/(({ref('BS.inventory', c)}+{ref('BS.inventory', p)})/2))", RATIO),
        ("Earnings per share", "Net income ÷ Weighted average shares", lambda c, p: f"={ref('IS.eps', c)}", EPS),
    ]
    for r, (name, formula_text, f, fmt) in enumerate(ratios, 5):
        ws.cell(r, 1, name)
        ws.cell(r, 2, formula_text)
        for i in range(layout.n):
            c = _col(layout.amount[i])
            p = _col(layout.amount[i + 1]) if i + 1 < layout.n else None
            val = f(c, p)
            cell = ws.cell(r, 3 + i, val if val else "n/a")
            cell.number_format = fmt
            cell.alignment = Alignment(horizontal="right")
    ws.cell(14, 1, "Return on assets and inventory turnover need the prior year; they are n/a for the oldest year.").font = Font(italic=True, size=9)
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 40
    for c in range(3, 3 + layout.n):
        ws.column_dimensions[_col(c)].width = 12
    return ws


def _charts(wb, m: Model, rows: dict, layout: Layout):
    ws = wb.create_sheet("Charts")
    ws["A1"] = f"{m.name} – Charts"
    ws["A1"].font = TITLE
    ws["A3"] = "Chart data (linked to the other sheets, oldest year first)"
    ws.cell(4, 1, "Fiscal year").font = BOLD
    n = layout.n
    oldest_first_cols = [_col(layout.amount[i]) for i in reversed(range(n))]
    for j, lab in enumerate(m.year_labels):
        ws.cell(4, 2 + j, lab).font = BOLD
    series = [
        ("Net sales", "IS.net_sales", ACCOUNTING), ("Gross margin", "IS.gross_margin", ACCOUNTING),
        ("Gross margin ratio", "R.4", PERCENT), ("Profit margin", "R.5", PERCENT),
        ("Operating activities", "CF.cfo", ACCOUNTING), ("Investing activities", "CF.cfi", ACCOUNTING),
        ("Financing activities", "CF.cff", ACCOUNTING), ("Total liabilities", "BS.total_liabilities", ACCOUNTING),
        ("Total shareholders' equity", "BS.equity", ACCOUNTING),
    ]
    for r, (name, key, fmt) in enumerate(series, 5):
        ws.cell(r, 1, name)
        for j, col in enumerate(oldest_first_cols):
            if key.startswith("R."):
                ratio_row = int(key[2:]) + 4  # ratio rows start at row 5
                ratio_col = _col(3 + (n - 1 - j))
                f = f"=Ratios!{ratio_col}{ratio_row}"
            else:
                sheet = key.split(".")[0]
                f = f"='{SHEET_KEYS[sheet]}'!{col}{rows[key]}"
            cell = ws.cell(r, 2 + j, f)
            cell.number_format = fmt
    cats = Reference(ws, min_col=2, max_col=1 + n, min_row=4)

    def add(chart, first, last, anchor, title, y_title):
        for r in range(first, last + 1):
            data = Reference(ws, min_col=1, max_col=1 + n, min_row=r)
            chart.add_data(data, from_rows=True, titles_from_data=True)
        chart.set_categories(cats)
        chart.title, chart.y_axis.title = title, y_title
        chart.height, chart.width = 7.5, 15
        chart.x_axis.delete = chart.y_axis.delete = False  # newer Excel hides axes otherwise
        chart.x_axis.tickLblPos = "low"  # keep year labels below negative bars
        if isinstance(chart, LineChart):
            for s in chart.series:
                s.smooth = False
        ws.add_chart(chart, anchor)

    span = f"{m.year_labels[0]}–{m.year_labels[-1]}"
    add(BarChart(), 5, 6, "A16", f"Net Sales and Gross Margin, {span}", "$ millions")
    line = LineChart()
    add(line, 7, 8, "J16", f"Gross Margin Ratio and Profit Margin, {span}", "% of net sales")
    line.y_axis.number_format = "0%"
    add(BarChart(), 9, 11, "A33", f"Cash Flows by Activity, {span}", "$ millions")
    stacked = BarChart()
    stacked.grouping, stacked.overlap = "stacked", 100
    add(stacked, 12, 13, "J33", f"Total Liabilities and Equity (= Total Assets), {span}", "$ millions")
    ws.column_dimensions["A"].width = 26
    for c in range(2, 2 + n):
        ws.column_dimensions[_col(c)].width = 13


def _checks_sheet(wb, m: Model, rows: dict, layout: Layout, checks: list[Check]):
    ws = wb.create_sheet("Checks")
    ws["A1"], ws["A2"] = m.name, "Accounting checks"
    ws["A1"].font, ws["A2"].font = TITLE, BOLD
    ws["A3"] = "Live checks (Excel formulas, should be 0)"
    ws["A3"].font = BOLD
    for i, lab in enumerate(reversed(m.year_labels)):
        c = ws.cell(4, 2 + i, lab)
        c.font, c.fill = BOLD, HEADER_FILL
    ws.cell(4, 1, "Check").font = BOLD
    ws.cell(4, 1).fill = HEADER_FILL
    live = [
        ("Total assets - (total liabilities + equity)",
         lambda c: f"='Balance Sheet'!{c}{rows['BS.total_assets']}-'Balance Sheet'!{c}{rows['BS.le']}"),
        ("Ending cash (cash flows) - cash (balance sheet)",
         lambda c: f"='Cash Flows'!{c}{rows['CF.cash_end']}-'Balance Sheet'!{c}{rows['BS.cash']}"),
        ("Net income (cash flows) - net income (income statement)",
         lambda c: f"='Cash Flows'!{c}{rows['CF.cf_ni']}-'Income Statement'!{c}{rows['IS.net_income']}"),
        ("Retained earnings (balance sheet) - roll-forward",
         lambda c: f"='Balance Sheet'!{c}{rows['BS.retained']}-'Retained Earnings'!{c}{rows['RE.re_end']}"),
    ]
    for r, (name, f) in enumerate(live, 5):
        ws.cell(r, 1, name)
        for i in range(layout.n):
            cell = ws.cell(r, 2 + i, f(_col(layout.amount[i])))
            cell.number_format = ACCOUNTING
    rng = f"B5:{_col(1 + layout.n)}{4 + len(live)}"
    ws.conditional_formatting.add(rng, CellIsRule(operator="notBetween", formula=["-1", "1"],
                                                  fill=PatternFill("solid", fgColor="F8CBAD")))
    ws.conditional_formatting.add(rng, CellIsRule(operator="between", formula=["-1", "1"],
                                                  fill=PatternFill("solid", fgColor="C6EFCE")))

    r0 = 6 + len(live)
    ws.cell(r0, 1, "Checks run by the agent").font = BOLD
    for c, h in enumerate(["Check", "Status", "What it means", "Differences ($m), newest first"], 1):
        cell = ws.cell(r0 + 1, c, h)
        cell.font, cell.fill = BOLD, HEADER_FILL
    for k, ch in enumerate(checks, r0 + 2):
        ws.cell(k, 1, ch.name)
        s = ws.cell(k, 2, ch.status)
        s.fill = PatternFill("solid", fgColor={"OK": "C6EFCE", "Review": "FFEB9C"}.get(ch.status, "F8CBAD"))
        ws.cell(k, 3, ch.explanation).alignment = Alignment(wrap_text=True, vertical="top")
        diffs = ", ".join("–" if d is None else f"{d:,.0f}" for d in reversed(ch.differences))
        ws.cell(k, 4, diffs)
    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["B"].width = 13
    ws.column_dimensions["C"].width = 60
    ws.column_dimensions["D"].width = 36
    for c in range(5, 2 + layout.n):
        ws.column_dimensions[_col(c)].width = 13


def _sources(wb, m: Model):
    ws = wb.create_sheet("Sources")
    ws["A1"] = "Where every line comes from"
    ws["A1"].font = TITLE
    ws["A2"] = "SEC XBRL tag used for each line, or how the line was derived from reported totals."
    for c, h in enumerate(["Statement", "Line", "Type", "SEC tag / derivation"], 1):
        cell = ws.cell(4, c, h)
        cell.font, cell.fill = BOLD, HEADER_FILL
    r = 5
    for st in (m.income, m.balance, m.retained, m.cash):
        for line in st.lines:
            if line.kind == "header":
                continue
            kind = {"input": "Reported", "plug": "Derived", "total": "Formula / check"}[line.kind]
            for c, v in enumerate([st.title, line.label, kind, line.source], 1):
                ws.cell(r, c, v)
            r += 1
    for col, w in zip("ABCD", (20, 52, 16, 110)):
        ws.column_dimensions[col].width = w


def _cover(ws, m: Model, checks: list[Check]):
    ws["B2"] = "Financial Statement Analysis"
    ws["B2"].font = TITLE
    info = [
        ("Company", m.name), ("Ticker", m.ticker), ("SEC CIK", m.cik),
        ("Fiscal years", f"{m.year_labels[0]}–{m.year_labels[-1]} (years ending {m.year_ends[0]} to {m.year_ends[-1]})"),
        ("Data source", "SEC EDGAR XBRL company facts (Form 10-K)"),
        ("Created", date.today().isoformat()),
        ("Checks", f"{sum(c.status == 'OK' for c in checks)} OK, {sum(c.status != 'OK' for c in checks)} to review (see Checks sheet)"),
        ("Built with", "Python agent by Gustav Krueger, based on his ACCT 2001 Target analysis"),
    ]
    for r, (k, v) in enumerate(info, 4):
        ws.cell(r, 2, k).font = BOLD
        ws.cell(r, 3, v)
    r = 4 + len(info) + 1
    if m.notes:
        ws.cell(r, 2, "Notes").font = BOLD
        for note in m.notes:
            ws.cell(r, 3, note)
            r += 1
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 100


def build_workbook(m: Model, checks: list[Check], path: str, memo: str | None = None) -> str:
    wb = Workbook()
    cover = wb.active
    cover.title = "Cover Sheet"
    _cover(cover, m, checks)
    rows = _assign_rows(m)
    layout = Layout(len(m.year_ends))
    for st in (m.income, m.balance, m.retained, m.cash):
        _write_statement(wb.create_sheet(st.title), m, st, rows, layout)
    _ratios(wb, m, rows, layout)
    _charts(wb, m, rows, layout)
    _checks_sheet(wb, m, rows, layout, checks)
    if memo:
        ws = wb.create_sheet("Analyst Notes")
        ws["A1"] = "Analyst notes (AI draft – review before use)"
        ws["A1"].font = TITLE
        for r, para in enumerate(memo.split("\n"), 3):
            ws.cell(r, 1, para).alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions["A"].width = 120
    _sources(wb, m)
    for ws in wb.worksheets:  # print each sheet on one page width, landscape
        ws.page_setup.orientation = "landscape"
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    wb.save(path)
    return path
