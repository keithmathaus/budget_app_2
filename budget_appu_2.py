# app.py
"""
Budget CSV Explorer - Streamlit app
Supports uploading CSV/Excel, quick filtering, interactive charts, and download.
Save this file as app.py and push to GitHub. Then connect the repo to Streamlit Cloud.
"""

import streamlit as st
import pandas as pd
import altair as alt
import io
import base64
from datetime import datetime

st.set_page_config(page_title="Budget CSV Explorer", layout="wide", initial_sidebar_state="expanded")

# ---- Helpers ----
@st.cache_data
def parse_file(file) -> pd.DataFrame:
    """
    Try to parse uploaded file. Supports CSV and Excel.
    """
    name = getattr(file, "name", "")
    try:
        if name.lower().endswith((".xls", ".xlsx")):
            return pd.read_excel(file)
        else:
            # try CSV (auto-detect separators)
            return pd.read_csv(file)
    except Exception as e:
        # try with a fallback encoding & options
        try:
            return pd.read_csv(file, encoding="latin1")
        except Exception:
            raise e

def clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    # strip column names
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]

    # try numeric conversions for object columns
    for c in df.columns:
        if df[c].dtype == object:
            sample = df[c].dropna().astype(str).head(30).tolist()
            if any(s.replace(',', '').replace('.', '').lstrip('(-+').isdigit() for s in sample):
                cleaned = df[c].astype(str).str.replace(',', '').str.replace('\u2009', '')
                cleaned = cleaned.str.replace('(', '-').str.replace(')', '')
                df[c] = pd.to_numeric(cleaned.replace(['', 'nan', '-', '--'], pd.NA), errors='coerce')
    return df

def to_csv_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_csv(buf, index=False)
    return buf.getvalue()

def download_link(df: pd.DataFrame, filename="filtered_budget.csv"):
    b = to_csv_bytes(df)
    b64 = base64.b64encode(b).decode()
    return f"data:file/csv;base64,{b64}"

# ---- Layout ----
st.title("📊 Budget CSV Explorer")
st.markdown("Upload a CSV or Excel file to explore, filter, visualize, and export budget data.")

# Upload or load sample
st.sidebar.header("Data")
uploaded = st.sidebar.file_uploader("Upload CSV / Excel", type=["csv", "xls", "xlsx"])
use_sample = st.sidebar.checkbox("Use sample dataset (if no upload)", value=False)

df = None
if uploaded:
    try:
        with st.spinner("Parsing file..."):
            df = parse_file(uploaded)
    except Exception as e:
        st.error(f"Failed to parse uploaded file: {e}")
        st.stop()
elif use_sample:
    # lightweight sample for demo (small)
    sample = {
        "Year": [2018, 2019, 2020, 2021, 2022],
        "Department": ["Health", "Education", "Defense", "Health", "Education"],
        "Expense": [120000, 150000, 130000, 140000, 160000],
        "Revenue": [200000, 210000, 180000, 220000, 230000],
    }
    df = pd.DataFrame(sample)
else:
    st.info("Upload a CSV/Excel file from the sidebar to get started, or check 'Use sample dataset'.")
    st.stop()

if df is None or df.empty:
    st.warning("No data found in file.")
    st.stop()

# Clean and prepare
df = clean_dataframe(df)

# Preview
with st.expander("Preview data (first rows)", expanded=False):
    st.dataframe(df.head(100))

# ---- Sidebar: filters & controls ----
st.sidebar.header("Filters & Visualization")
# Try detect a year column
possible_year_cols = [c for c in df.columns if pd.api.types.is_integer_dtype(df[c]) or
                      (pd.api.types.is_numeric_dtype(df[c]) and df[c].dropna().between(1900, 2100).any())]
selected_year_col = None
if possible_year_cols:
    # prefer column named 'year' if present
    for c in possible_year_cols:
        if "year" in c.lower():
            selected_year_col = c
            break
    if selected_year_col is None:
        selected_year_col = possible_year_cols[0]

non_numeric_cols = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]
numeric_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]

# Year range
year_range = None
if selected_year_col:
    years = sorted([int(y) for y in df[selected_year_col].dropna().unique()])
    if years:
        if len(years) == 1:
            year_range = (years[0], years[0])
        else:
            year_range = st.sidebar.select_slider("Year range", options=years, value=(years[0], years[-1]))

# Category (non-numeric) selection
category_col = None
if non_numeric_cols:
    category_col = st.sidebar.selectbox("Category column (optional)", options=[None] + non_numeric_cols, index=0)

# metric for charts
metric_col = None
if numeric_cols:
    metric_col = st.sidebar.selectbox("Metric to visualize (numeric)", options=[None] + numeric_cols)

# search column + text
search_col = None
if non_numeric_cols:
    search_col = st.sidebar.selectbox("Quick search column (optional)", options=[None] + non_numeric_cols, index=0)
search_term = None
if search_col:
    search_term = st.sidebar.text_input("Search term (case-insensitive)")

# Reset filters (button)
if st.sidebar.button("Reset (reload)"):
    st.experimental_rerun()

# ---- Apply filters ----
filtered = df.copy()
if selected_year_col and year_range:
    filtered = filtered[filtered[selected_year_col].between(year_range[0], year_range[1])]

if category_col:
    cats = sorted(filtered[category_col].dropna().unique())
    chosen = st.sidebar.multiselect("Filter categories", options=cats, default=cats)
    if chosen:
        filtered = filtered[filtered[category_col].isin(chosen)]

if search_col and search_term:
    filtered = filtered[filtered[search_col].astype(str).str.contains(search_term, case=False, na=False)]

# Show filtered table
st.subheader(f"Filtered data — {len(filtered)} rows")
left, right = st.columns([3, 1])
with left:
    st.dataframe(filtered)
with right:
    st.markdown("**Summary statistics**")
    st.write(filtered.describe(include="all").T)

# ---- Visualizations ----
st.subheader("Visualizations")
if metric_col:
    st.markdown(f"**Metric:** {metric_col}")
    if selected_year_col:
        # if category exists and not too many unique categories -> stacked/grouped
        if category_col and filtered[category_col].nunique() <= 15:
            agg = filtered.groupby([selected_year_col, category_col])[metric_col].sum().reset_index()
            chart = alt.Chart(agg).mark_bar().encode(
                x=alt.X(f"{selected_year_col}:O", title=selected_year_col),
                y=alt.Y(f"{metric_col}:Q", title=metric_col),
                color=alt.Color(f"{category_col}:N"),
                tooltip=[selected_year_col, category_col, metric_col]
            ).properties(width=800, height=400)
            st.altair_chart(chart, use_container_width=True)

            st.markdown("**Trends by category (line)**")
            line = alt.Chart(agg).mark_line(point=True).encode(
                x=alt.X(f"{selected_year_col}:O"),
                y=alt.Y(f"{metric_col}:Q"),
                color=alt.Color(f"{category_col}:N"),
                tooltip=[selected_year_col, category_col, metric_col]
            ).properties(width=800, height=400)
            st.altair_chart(line, use_container_width=True)
        else:
            agg = filtered.groupby(selected_year_col)[metric_col].sum().reset_index()
            line = alt.Chart(agg).mark_line(point=True).encode(
                x=alt.X(f"{selected_year_col}:O", title=selected_year_col),
                y=alt.Y(f"{metric_col}:Q", title=metric_col),
                tooltip=[selected_year_col, metric_col]
            ).properties(width=800, height=400)
            st.altair_chart(line, use_container_width=True)
    else:
        st.info("No year-like column detected — showing histogram of the metric.")
        hist = alt.Chart(filtered).mark_bar().encode(
            alt.X(f"{metric_col}:Q", bin=True),
            y="count()"
        ).properties(width=800, height=300)
        st.altair_chart(hist, use_container_width=True)
else:
    st.info("Pick a numeric metric from the sidebar to visualize trends or distributions.")

# ---- Export ----
st.markdown("---")
st.subheader("Export & Sharing")
if not filtered.empty:
    href = download_link(filtered)
    st.markdown(f"[Download filtered CSV]({href})")
else:
    st.info("Filtered dataset is empty — adjust filters to enable download.")

# Small aggregates
st.subheader("Simple aggregates")
if metric_col:
    total = filtered[metric_col].sum(skipna=True)
    mean = filtered[metric_col].mean(skipna=True)
    st.metric(label=f"Total {metric_col}", value=f"{total:,.2f}")
    st.metric(label=f"Mean {metric_col}", value=f"{mean:,.2f}")

# Footer
st.caption(f"Generated {datetime.utcnow().isoformat()} UTC")
