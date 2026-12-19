"""Web app for the financial statement analysis agent.

Start locally with:   streamlit run app.py
"""
import os

import pandas as pd
import streamlit as st

from agent.commentary import ratios
from agent.pipeline import analyze
from agent.sec_data import SecError

st.set_page_config(page_title="Financial Statement Analysis Agent", layout="wide")

# On Streamlit Cloud the keys come from the app's secrets; locally from the terminal environment.
for key in ("SEC_USER_AGENT", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL"):
    try:
        if key in st.secrets and not os.environ.get(key):
            os.environ[key] = st.secrets[key]
    except Exception:
        pass

st.title("Financial Statement Analysis Agent")
st.write(
    "Enter the ticker of a US-listed company. The agent pulls five years of 10-K data from the SEC, "
    "builds the income statement, balance sheet, retained earnings and cash flows, runs horizontal and "
    "vertical analysis and eight ratios, checks that the statements tie out, and writes analyst notes."
)

with st.form("ticker_form"):
    col1, col2 = st.columns([3, 1])
    ticker = col1.text_input("Ticker", value="TGT", max_chars=10, help="For example TGT (Target), COST (Costco), WMT (Walmart)")
    with_ai = col2.checkbox("AI analyst notes", value=bool(os.environ.get("ANTHROPIC_API_KEY")),
                            disabled=not os.environ.get("ANTHROPIC_API_KEY"))
    run = st.form_submit_button("Analyze")


WIDE_LABELS = {"_index": st.column_config.TextColumn(width="large")}


def table(statement, labels):
    data = {}
    for line in statement.lines:
        if line.kind == "header":
            continue
        data[line.label] = line.values
    df = pd.DataFrame(data, index=labels).T
    return df[list(reversed(labels))]


if run and ticker.strip():
    try:
        with st.spinner(f"Loading {ticker.upper()} from the SEC and building the analysis..."):
            model, checks, memo, path = analyze(ticker, with_memo=with_ai)
    except SecError as e:
        st.error(str(e))
        st.stop()
    except Exception as e:  # show a readable message instead of a crash
        st.error(f"The analysis could not be built for {ticker.upper()}: {e}")
        st.stop()

    st.subheader(f"{model.name} ({model.ticker}) · {model.year_labels[0]}–{model.year_labels[-1]}")
    with open(path, "rb") as f:
        st.download_button("Download the Excel workbook", f, file_name=path.name,
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    ok = sum(c.status == "OK" for c in checks)
    st.markdown(f"**Accounting checks:** {ok} of {len(checks)} OK")
    for c in checks:
        icon = {"OK": "✅", "Review": "⚠️"}.get(c.status, "❔")
        st.write(f"{icon} **{c.name}** – {c.explanation}")
    for note in model.notes:
        st.info(note)

    if memo:
        st.subheader("Analyst notes (AI draft)")
        st.markdown(memo)

    labels = model.year_labels
    tabs = st.tabs(["Income statement", "Balance sheet", "Retained earnings", "Cash flows", "Ratios"])
    for tab, stmt in zip(tabs[:4], (model.income, model.balance, model.retained, model.cash)):
        with tab:
            df = table(stmt, labels)
            st.caption("USD millions, except per-share amounts; shares in millions")
            styled = df.style.format("{:,.0f}", na_rep="–")
            per_share = [i for i in df.index if "per share" in i.lower()]
            if per_share:
                styled = styled.format("{:,.2f}", na_rep="–", subset=pd.IndexSlice[per_share, :])
            st.dataframe(styled, width="stretch", column_config=WIDE_LABELS)
            base = stmt.get(stmt.vertical_base).values
            changes = df.pct_change(axis=1, periods=-1).iloc[:, :-1]
            st.caption("Horizontal analysis: change vs. prior year")
            st.dataframe(changes.style.format("{:.1%}", na_rep="–"), width="stretch", column_config=WIDE_LABELS)
    with tabs[4]:
        r = pd.DataFrame(ratios(model), index=labels).T[list(reversed(labels))]
        st.dataframe(r.style.format("{:,.2f}", na_rep="n/a"), width="stretch", column_config=WIDE_LABELS)
    st.caption("Source: SEC EDGAR XBRL company facts (Form 10-K). The Sources sheet in the workbook shows "
               "the SEC item behind every line.")
