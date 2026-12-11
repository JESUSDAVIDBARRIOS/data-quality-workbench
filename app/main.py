from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from app.io import serialize_dataset, to_json_bytes
from app.quality import normalize, quality_report, validate
from app.sources import BUCKET, fetch_api, list_raw_objects, put_object, read_s3_object

load_dotenv()

st.set_page_config(page_title="Clearline · Data quality", page_icon="◈", layout="wide")
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=DM+Sans:wght@400;500;600;700&display=swap');
html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
.stApp { background: #f5f7f6; }
[data-testid="stSidebar"] { background: #102a2a; }
[data-testid="stSidebar"] * { color: #e5f3ed !important; }
.brand { color:#e5f3ed; font-size:20px; font-weight:700; letter-spacing:-.04em; margin: 4px 0 2px; }
.brand span { color:#7ee0b1; }
.muted { color:#aac6bb; font-size:12px; margin-bottom:28px; }
.eyebrow { color:#39765e; font-size:11px; font-weight:700; letter-spacing:.14em; text-transform:uppercase; }
.hero { background:linear-gradient(115deg,#102a2a,#19413b); border-radius:16px; padding:24px 28px; color:#f3fff9; margin-bottom:22px; }
.hero h1 { font-size:29px; letter-spacing:-.04em; margin:4px 0 5px; color:#f3fff9; }
.hero p { color:#b7d4c9; margin:0; font-size:14px; }
.hero .eyebrow { color:#7ee0b1; }
[data-testid="stMetric"] { background:white; border:1px solid #e4ebe7; border-radius:12px; padding:14px 16px; }
[data-testid="stMetricLabel"] { color:#587067; }
.stButton button[kind="primary"] { background:#087858; border-color:#087858; }
div[data-testid="stDataFrame"] { border:1px solid #e4ebe7; border-radius:10px; }
.small-note { color:#657a72; font-size:12px; }
</style>
""", unsafe_allow_html=True)

st.sidebar.markdown('<div class="brand">clearline<span> / </span>quality</div><div class="muted">LOCAL DATA WORKBENCH</div>', unsafe_allow_html=True)
st.sidebar.markdown("### Intake")
source = st.sidebar.radio("Choose a source", ["Paginated mock API", "Local S3 bucket (Moto)"])
if source == "Paginated mock API":
    page_size = st.sidebar.slider("Records per API page", 5, 30, int(os.getenv("MOCK_API_PAGE_SIZE", "10")), 5)
    rate_options = [0, 2, 3, 4]
    rate_default = int(os.getenv("MOCK_API_RATE_LIMIT_EVERY", "3"))
    rate_every = st.sidebar.selectbox("Simulate HTTP 429 every", rate_options, index=rate_options.index(rate_default) if rate_default in rate_options else 2, format_func=lambda n: "Never" if n == 0 else f"{n}rd page" if n == 3 else f"{n}nd page" if n == 2 else f"{n}th page")
    load_label = "Fetch all API pages"
    source_detail = f"{page_size} rows per page · retry 429 every {rate_every} pages" if rate_every else f"{page_size} rows per page · no rate limits"
else:
    objects = list_raw_objects()
    selected_key = st.sidebar.selectbox("Raw object", objects, format_func=lambda key: key.removeprefix("raw/"))
    load_label = "Load selected object"
    source_detail = f"s3://{BUCKET}/{selected_key} · Moto local"

st.sidebar.markdown("---")
st.sidebar.caption("Formats: CSV · JSON · JSONL · Parquet")
st.markdown('<div class="hero"><div class="eyebrow">LOCAL INTAKE STUDIO</div><h1>Make every row count.</h1><p>Inspect, standardize, validate, and route records with a clear audit trail.</p></div>', unsafe_allow_html=True)

if st.sidebar.button(load_label, type="primary", use_container_width=True):
    try:
        data = fetch_api(page_size, rate_every) if source == "Paginated mock API" else read_s3_object(selected_key)
        st.session_state["input_frame"] = data
        st.session_state["source_detail"] = source_detail
        st.session_state.pop("result", None)
        st.rerun()
    except Exception as exc:
        st.sidebar.error(f"Could not load source: {exc}")

if "input_frame" not in st.session_state:
    st.info("Choose a source and load a dataset from the left. The seeded customer data includes a few intentional quality issues.")
    st.stop()

raw = st.session_state["input_frame"].copy()
st.caption(f"SOURCE  /  {st.session_state['source_detail']}")
m1, m2, m3 = st.columns(3)
m1.metric("Rows loaded", f"{len(raw):,}")
m2.metric("Input columns", len(raw.columns))
m3.metric("Source", "Mock API" if source == "Paginated mock API" else "Moto S3")

tabs = st.tabs(["01  Inspect", "02  Map & validate", "03  Results & export"])
with tabs[0]:
    st.subheader("Dataset preview")
    st.caption(f"Showing the first 20 of {len(raw)} records")
    st.dataframe(raw.head(20), use_container_width=True, hide_index=True)
    with st.expander("Column profile"):
        profile = pd.DataFrame({"column": raw.columns, "type": [str(t) for t in raw.dtypes], "missing": [int(raw[c].isna().sum()) for c in raw.columns], "distinct": [int(raw[c].nunique(dropna=True)) for c in raw.columns]})
        st.dataframe(profile, hide_index=True, use_container_width=True)

with tabs[1]:
    st.subheader("Map and standardize columns")
    st.caption("Rename source fields to a consistent schema. Whitespace is trimmed and empty strings become null.")
    mapping = {}
    cols = st.columns(2)
    for i, col in enumerate(raw.columns):
        mapping[col] = cols[i % 2].text_input(f"{col}  →", value=col, key=f"map_{col}")
    normalized = normalize(raw, mapping)
    st.markdown("#### Validation rules")
    name_candidates = [c for c in normalized.columns]
    default_required = [c for c in ["customer_id", "full_name"] if c in name_candidates]
    required = st.multiselect("Required fields", name_candidates, default=default_required)
    c1, c2 = st.columns(2)
    email_options = ["(none)"] + name_candidates
    email_default = name_candidates.index("email") + 1 if "email" in name_candidates else 0
    email_col = c1.selectbox("Validate email format", email_options, index=email_default)
    numeric_default = name_candidates.index("annual_spend") if "annual_spend" in name_candidates else 0
    numeric_col = c2.selectbox("Numeric field with minimum", ["(none)"] + name_candidates, index=numeric_default + 1 if "annual_spend" in name_candidates else 0)
    min_value = c2.number_input("Minimum allowed", value=0.0, step=10.0, disabled=numeric_col == "(none)")
    if st.button("Run quality pipeline", type="primary"):
        accepted, quarantine = validate(normalized, required, None if email_col == "(none)" else email_col, None if numeric_col == "(none)" else numeric_col, None if numeric_col == "(none)" else min_value)
        report = quality_report(len(normalized), accepted, quarantine)
        report["source"] = st.session_state["source_detail"]
        report["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
        st.session_state["result"] = {"accepted": accepted, "quarantine": quarantine, "report": report, "mapping": mapping}
        st.rerun()
    st.markdown("#### Normalized preview")
    st.dataframe(normalized.head(8), use_container_width=True, hide_index=True)

with tabs[2]:
    if "result" not in st.session_state:
        st.info("Run the quality pipeline to see accepted and quarantined records here.")
    else:
        result = st.session_state["result"]
        accepted, quarantine, report = result["accepted"], result["quarantine"], result["report"]
        x1, x2, x3 = st.columns(3)
        x1.metric("Accepted", f"{len(accepted):,}")
        x2.metric("Quarantined", f"{len(quarantine):,}")
        x3.metric("Acceptance rate", f"{report['summary']['acceptance_rate']:.0%}")
        st.markdown("#### Row-level issues")
        if quarantine.empty:
            st.success("All records passed the configured rules.")
        else:
            st.dataframe(quarantine, use_container_width=True, hide_index=True)
        left, right = st.columns(2)
        with left:
            st.markdown("#### Accepted records")
            st.dataframe(accepted, use_container_width=True, hide_index=True, height=240)
        with right:
            st.markdown("#### Quality report")
            st.json(report)
        fmt = st.selectbox("Export format", ["CSV", "JSONL", "Parquet"])
        clean_bytes, ext, mime = serialize_dataset(accepted, fmt)
        quarantine_bytes, _, _ = serialize_dataset(quarantine, fmt)
        report_bytes = to_json_bytes(report)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        d1, d2, d3 = st.columns(3)
        d1.download_button("Download clean data", clean_bytes, f"customers-clean.{ext}", mime, use_container_width=True)
        d2.download_button("Download quarantine", quarantine_bytes, f"customers-quarantine.{ext}", mime, use_container_width=True)
        d3.download_button("Download quality report", report_bytes, "quality-report.json", "application/json", use_container_width=True)
        if st.button("Write outputs to local S3", help="Writes accepted, quarantine, and report objects to clean/, quarantine/, and reports/ prefixes."):
            put_object(f"clean/customers-{stamp}.{ext}", clean_bytes, mime)
            put_object(f"quarantine/customers-{stamp}.{ext}", quarantine_bytes, mime)
            put_object(f"reports/quality-{stamp}.json", report_bytes, "application/json")
            st.success(f"Saved outputs in s3://{BUCKET}/ (Moto local).")
