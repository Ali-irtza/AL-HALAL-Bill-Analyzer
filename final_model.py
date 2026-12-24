"""AL-HALAL Bill Analyzer — Streamlit entry point."""
from __future__ import annotations

import os

import pandas as pd
import streamlit as st

from bill_core import INPUT_FIELDS, Extraction, extract_bills, review_rows, totals, export_xlsx
from demo import SAMPLES, sample_image, sample_results
from providers import make_providers, prepare_image

st.set_page_config(page_title="AL-HALAL | Bill Analyzer", page_icon="🧾", layout="wide")

st.markdown("""
<style>
.block-container {max-width: 1320px; padding-top: 2.1rem; padding-bottom: 2rem;}
[data-testid="stSidebar"] {border-right:1px solid #dce8e5;}
[data-testid="stMetric"] {background: #ffffff; border:1px solid #dce8e5; border-radius: 12px; padding: 14px 17px;}
[data-testid="stMetricValue"] {font-size: 1.75rem;}
.stMarkdown h1 {font-size: 2.25rem; letter-spacing:-.055rem;}
.stMarkdown h2 {font-size:1.35rem; letter-spacing:-.025rem;}
.stMarkdown h3 {font-size:1.1rem;}
div[data-testid="stVerticalBlockBorderWrapper"] {border-color:#dce8e5;}
</style>
""", unsafe_allow_html=True)


def setting(name, default=""):
    # Environment values override Streamlit secrets. Missing secret files are normal.
    val = os.getenv(name)
    if val is None:
        try:
            val = st.secrets.get(name, default)
        except Exception:
            val = default
    val = str(val).strip()
    return "" if val.lower().startswith(("your_", "your-")) else val


config = {key: setting(key) for key in ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY",
                                    "GEMINI_MODEL", "OPENROUTER_MODEL", "GROQ_MODEL")}
config = {key: value for key, value in config.items() if value}
providers = make_providers(config)

# Existing installations can still enable live mode with configured secrets.
# Public recruiters can use a sample even when no external services are configured.
live_allowed = setting("ALLOW_LIVE_UPLOADS", "false").lower() in {"true", "1", "yes"}
live_ready = bool(providers) and live_allowed

if "batch" not in st.session_state:
    st.session_state.batch = sample_results()
    st.session_state.batch_mode = "Demo"
    st.session_state.revision = 0


def replace_batch(batch, mode):
    st.session_state.batch = batch
    st.session_state.batch_mode = mode
    st.session_state.revision += 1


with st.sidebar:
    st.markdown("### AL-HALAL / Bills")
    st.caption("Document processing workspace")
    mode = st.radio("Mode", ["Sample workspace", "Process my bills"], index=0)
    st.divider()
    st.markdown("**Workflow**")
    st.markdown("1. Select bills\n2. Extract fields\n3. Review & correct\n4. Export Excel")
    st.divider()
    st.markdown("**Vision providers**")
    for name in ("Gemini", "OpenRouter", "Groq"):
        configured = any(p.name == name for p in providers)
        st.caption(f"{'●' if configured and live_ready else '○'}  {name} — {'Available' if configured and live_ready else 'Not enabled'}")
    st.caption("Demo mode never contacts an AI provider.")
    st.markdown("[Source code](https://github.com/Ali-irtza/AL-HALAL-Bill-Analyzer)")

st.title("Bill Analyzer")
st.write("Convert service invoices into a verified, Excel-ready monthly summary.")
st.caption("AL-HALAL A/C & refrigerator repair · Invoice extraction workspace")

if mode == "Sample workspace":
    with st.container(border=True):
        a, b = st.columns([3, 1])
        a.markdown("### Sample workspace")
        a.caption("Three fabricated invoices with pre-filled extraction results. Correct the missing subtotal on bill 6103 to test the review workflow. No keys needed.")
        if b.button("Reset sample", type="secondary", use_container_width=True) or st.session_state.batch_mode != "Demo":
            replace_batch(sample_results(), "Demo")
        with st.expander("View synthetic sample bills", expanded=False):
            cols = st.columns(3)
            for col, sample in zip(cols, SAMPLES):
                col.image(sample_image(sample), caption=f"Sample bill {sample['S.NO.']}", use_container_width=True)
else:
    with st.container(border=True):
        st.markdown("### Upload service bills")
        if not live_ready:
            st.warning("Live extraction is disabled. Configure at least one provider key and enable ALLOW_LIVE_UPLOADS in deployment settings to process real bills.")
        st.caption("JPG, JPEG or PNG · up to 10 MB each · maximum 40 per batch")
        uploaded = st.file_uploader("Select invoice images", type=["jpg", "jpeg", "png"], accept_multiple_files=True)
        permission = st.checkbox("I have permission to process these invoices and send their contents to configured AI providers.")
        if st.button("Extract invoice fields", type="primary",
                     disabled=not (live_ready and uploaded and permission)):
            if len(uploaded) > 40:
                st.error("Select at most 40 invoices per batch.")
            else:
                valid, rejected = [], {}
                # Retain one output per filename even when an upload cannot be decoded.
                for index, item in enumerate(uploaded):
                    try:
                        valid.append(prepare_image(item.name, item.getvalue()))
                    except Exception:
                        rejected[index] = Extraction(item.name, {}, "None", "Invalid upload")
                bar = st.progress(0, text="Preparing invoices")
                def update(provider, complete, total):
                    bar.progress(complete / total if total else 0, text=f"{provider} · {complete}/{total} complete")
                extracted = extract_bills(valid, providers, update) if valid else []
                completed = iter(extracted)
                ordered = [rejected[index] if index in rejected else next(completed)
                           for index in range(len(uploaded))]
                replace_batch(ordered, "Live")
                bar.progress(1.0, text="Extraction finished. Review the results below.")

show_batch = st.session_state.batch_mode == ("Demo" if mode == "Sample workspace" else "Live")

if show_batch:
    batch = st.session_state.batch
    st.markdown("## Review & export")
    metrics = st.container()
    st.caption("Edit uncertain fields directly in the table. Calculated amounts are refreshed automatically; flagged bills are excluded from financial totals.")
    originals = review_rows(batch)
    editor_rows = []
    for row in originals:
        record = {field: row[field] for field in INPUT_FIELDS}
        record["TOTAL IN AED"] = float(record["TOTAL IN AED"]) if record["TOTAL IN AED"] is not None else None
        editor_rows.append({"Source file": row["Source file"], "Provider": row["Provider"], **record})
    frame = pd.DataFrame(editor_rows)
    if not frame.empty:
        frame["QTY"] = frame["QTY"].astype("Int64")
        frame["TOTAL IN AED"] = frame["TOTAL IN AED"].astype("Float64")
        edited = st.data_editor(
            frame, key=f"ed_{st.session_state.revision}", hide_index=True, num_rows="fixed",
            disabled=["Source file", "Provider"], use_container_width=True,
            column_config={
                "Source file": st.column_config.TextColumn("Source", width="medium"),
                "Provider": st.column_config.TextColumn("Provider"),
                "S.NO.": st.column_config.TextColumn("Bill no."),
                "Date": st.column_config.TextColumn("Date", help="DD.MM.YYYY"),
                "DESCRIPTION": st.column_config.TextColumn("Description", width="medium"),
                "QTY": st.column_config.NumberColumn("Qty", min_value=1, max_value=100000, step=1, format="%d"),
                "TOTAL IN AED": st.column_config.NumberColumn("Subtotal (AED)", min_value=0.0, max_value=99999999.99, step=0.01, format="%.2f"),
            })
        rows = review_rows([Extraction(str(r["Source file"]), r, str(r["Provider"])) for r in edited.to_dict("records")])
        sums = totals(rows)
        ready = sum(r["Status"] == "Ready" for r in rows)
        with metrics:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Bills received", len(rows))
            c2.metric("Ready for export", ready)
            c3.metric("Needs review", len(rows) - ready)
            c4.metric("Ready total · AED", f"{sums['TOTAL IN COST']:,.2f}")
        flagged = [r for r in rows if r["Status"] != "Ready"]
        left, right = st.columns([2, 1])
        with left:
            with st.container(border=True):
                st.markdown("### Review queue")
                if flagged:
                    for row in flagged:
                        st.warning(f"{row['Source file']} — {row['Review notes']}")
                else:
                    st.success("All bills are ready for export.")
                st.caption("Review status validates fields and duplicate IDs, not the factual accuracy of the original invoice. Verify every value against the image.")
        with right:
            with st.container(border=True):
                st.markdown("### Monthly totals")
                st.write(f"Subtotal   ·   AED {sums['TOTAL IN AED']:,.2f}")
                st.write(f"VAT (5%)   ·   AED {sums['5% VAT']:,.2f}")
                st.markdown(f"**Grand total · AED {sums['TOTAL IN COST']:,.2f}**")
                st.download_button("Download Excel workbook", data=export_xlsx(rows),
                                   file_name="AL_HALAL_Monthly_Bills.xlsx",
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                   type="primary", use_container_width=True)
                st.caption("Includes Monthly Bills, Review and Extraction Log worksheets.")
    else:
        st.info("No results yet.")
else:
    st.info("Upload and extract a batch to start reviewing invoices.")

st.divider()
st.caption("Built by Ali Irtza · AI-assisted extraction requires human verification. The sample workspace uses synthetic data.")
