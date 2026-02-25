import streamlit as st
from google import genai
import openai
import PIL.Image
import base64
import json
import pandas as pd
import time
from io import BytesIO
from openpyxl.styles import Border, Side, Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter

st.set_page_config(page_title="AL-HALAL Bill Extractor", layout="centered")
st.title("Bill to Excel Converter")
st.write("Upload the pictures of your monthly bills below.")

# ─── API Keys ─────────────────────────────────────────────
try:
    GEMINI_API_KEY     = st.secrets["GEMINI_API_KEY"]
    OPENROUTER_API_KEY = st.secrets["OPENROUTER_API_KEY"]
    GROQ_API_KEY       = st.secrets["GROQ_API_KEY"]
except Exception:
    # Running locally — paste your real keys here
    GEMINI_API_KEY     = "YOUR_GEMINI_KEY_HERE"
    OPENROUTER_API_KEY = "YOUR_OPENROUTER_KEY_HERE"
    GROQ_API_KEY       = "YOUR_GROQ_KEY_HERE"
# ──────────────────────────────────────────────────────────

GEMINI_MAX_REQUESTS = 20
GEMINI_BATCH_SIZE   = 2
NEMOTRON_BATCH_SIZE = 2
NEMOTRON_MODEL      = "nvidia/nemotron-nano-12b-v2-vl:free"
GROQ_MODEL          = "meta-llama/llama-4-scout-17b-16e-instruct"

# API Clients
gemini_client = genai.Client(api_key=GEMINI_API_KEY)
openrouter_client = openai.OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=OPENROUTER_API_KEY,
)
groq_client = openai.OpenAI(
    base_url="https://api.groq.com/openai/v1",
    api_key=GROQ_API_KEY,
)

# ─── Helpers ──────────────────────────────────────────────

def get_batches(file_list, size):
    for i in range(0, len(file_list), size):
        yield file_list[i:i + size]

def image_to_base64(uploaded_file):
    img_bytes = uploaded_file.read()
    uploaded_file.seek(0)
    return base64.b64encode(img_bytes).decode("utf-8")

def get_image_mime(uploaded_file):
    return "image/png" if uploaded_file.name.lower().endswith(".png") else "image/jpeg"

def apply_math(data):
    try:
        subtotal = float(str(data.get("TOTAL IN AED", 0)).replace(",", ""))
        data["UNIT PRICE"]    = subtotal
        data["5% VAT"]        = round(subtotal * 0.05, 2)
        data["TOTAL IN COST"] = round(subtotal + data["5% VAT"], 2)
    except (ValueError, TypeError):
        pass
    return data

def clean_unknown(data):
    """Replace UNKNOWN values with empty string for cleaner output."""
    return {k: ("" if str(v).strip().upper() == "UNKNOWN" else v) for k, v in data.items()}

def has_empty_fields(result):
    """Returns True if any important field is missing, blank, or UNKNOWN."""
    important = ["S.NO.", "Date", "TOTAL IN AED", "DESCRIPTION"]
    for field in important:
        val = str(result.get(field, "")).strip()
        if not val or val.upper() == "UNKNOWN" or val == "0" or val == "0.0":
            return True
    return False

def is_groq_rate_limit_error(e):
    """Detects if the error is a Groq rate limit (429)."""
    error_str = str(e).lower()
    return "429" in str(e) or "rate_limit" in error_str or "rate limit" in error_str

def build_prompt(num_images):
    return f"""
    I am sending you {num_images} handwritten service bill image(s) from 'AL HALLA A/C & REF. REPAIRING'.
    Analyze ALL {num_images} bills carefully — one result per bill, IN ORDER.

    Return ONLY a valid JSON array with exactly {num_images} objects. Each object must have these exact keys:

    {{
        "S.NO.": "The red bill number at the top left in red color (e.g., 6070)",
        "Date": "The date at the top right in DD.MM.YYYY format (e.g., 18.07.2026)",
        "Emirate": "The area written at the bottom of the description (e.g., Rigga, Ajman, RAK, DPC Dubai)",
        "Flat Number": "Copy the flat/shop number exactly as written (e.g., Flat no 303, Shop 5). If unclear, copy as-is.",
        "DESCRIPTION": "Write ONLY the heading on the first line of the description box (e.g., 'Washing Repair', 'Oven Repair'). Do NOT include Flat No, Emirate, or any other details.",
        "QTY": "Count total items repaired. If two separate items, add them (e.g., 1+1=2). Return as a number. Look ONLY in the QTY column for quantity.",
        "UNIT PRICE": 0.0,
        "TOTAL IN AED": 0.0
    }}

    Extraction Rules:
    1. 'TOTAL IN AED' must be the 'Sub Total' amount written on the bill. Return as a number only, no text.
    2. If text says ('Rigga- Flat No- 303'), put 'Rigga' in 'Emirate' and 'Flat No-303' in 'Flat Number'.
    3. The array must contain exactly {num_images} objects in the same order as the images given.
    4. If you are not clear about any field, put 'UNKNOWN' as the value. Do NOT leave it blank.
    5. QTY must always be a number. If two items, add quantities together.
    6. Return ONLY the raw JSON array. No markdown, no explanation, no extra text.
    """

def parse_response(json_text, batch_files):
    json_text = json_text.replace("```json", "").replace("```", "").strip()
    results = json.loads(json_text)
    if not isinstance(results, list):
        results = [results]
    # Apply math first, then clean UNKNOWN to empty string
    return [clean_unknown(apply_math(r)) for r in results]

# ─── Model Processors ─────────────────────────────────────

def process_batch_gemini(batch_files):
    images = [PIL.Image.open(f) for f in batch_files]
    prompt = build_prompt(len(images))
    try:
        response = gemini_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=images + [prompt]
        )
        return parse_response(response.text, batch_files), None
    except Exception as e:
        return None, str(e)

def process_batch_nemotron(batch_files):
    prompt = build_prompt(len(batch_files))
    content = []
    for f in batch_files:
        content.append({
            "type": "image_url",
            "image_url": {"url": f"data:{get_image_mime(f)};base64,{image_to_base64(f)}"}
        })
    content.append({"type": "text", "text": prompt})
    try:
        response = openrouter_client.chat.completions.create(
            model=NEMOTRON_MODEL,
            messages=[{"role": "user", "content": content}],
        )
        return parse_response(response.choices[0].message.content, batch_files), None
    except Exception as e:
        return None, str(e)

def process_single_groq(single_file):
    """Sends ONE image to Groq. Used only as a fallback."""
    single_file.seek(0)
    prompt = build_prompt(1)
    content = [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": f"data:{get_image_mime(single_file)};base64,{image_to_base64(single_file)}"}}
    ]
    try:
        response = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": content}],
        )
        results = parse_response(response.choices[0].message.content, [single_file])
        return results[0] if results else None, None
    except Exception as e:
        return None, str(e)

# ─── Excel with Borders, Sort & Totals Row ────────────────

def save_to_excel(data_list):
    df = pd.DataFrame(data_list)

    column_order = ["S.NO.", "Date", "Emirate", "Flat Number", "DESCRIPTION",
                    "QTY", "UNIT PRICE", "TOTAL IN AED", "5% VAT", "TOTAL IN COST"]
    final_columns = [col for col in column_order if col in df.columns]
    df = df[final_columns]

    # ── Force numeric columns ──────────────────────────────
    numeric_cols = ["QTY", "UNIT PRICE", "TOTAL IN AED", "5% VAT", "TOTAL IN COST"]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    # ── Sort by S.NO. numerically ──────────────────────────
    def sort_key(val):
        try:
            return int(str(val).strip())
        except Exception:
            return 999999  # ERROR rows go to the bottom

    df = df.iloc[df["S.NO."].map(sort_key).argsort()].reset_index(drop=True)

    # ── Build TOTALS row ───────────────────────────────────
    totals_row = {col: "" for col in final_columns}
    totals_row["DESCRIPTION"] = "TOTAL"
    for col in ["UNIT PRICE", "TOTAL IN AED", "5% VAT", "TOTAL IN COST"]:
        if col in df.columns:
            totals_row[col] = round(df[col].sum(), 2)

    df = pd.concat([df, pd.DataFrame([totals_row])], ignore_index=True)

    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Monthly Bills")
        ws = writer.sheets["Monthly Bills"]

        thin   = Side(style="thin")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)

        # Header style — blue background, white bold text
        header_fill  = PatternFill("solid", fgColor="2F75B6")
        header_font  = Font(bold=True, color="FFFFFF", size=11)
        header_align = Alignment(horizontal="left", vertical="center", wrap_text=True)

        # Totals row style — light blue background, bold text
        totals_fill = PatternFill("solid", fgColor="D6E4F0")
        totals_font = Font(bold=True, size=11)

        total_row_idx = ws.max_row  # last row is always totals

        # Apply header row styling
        for cell in ws[1]:
            cell.border    = border
            cell.fill      = header_fill
            cell.font      = header_font
            cell.alignment = header_align

        # Apply data rows styling
        for row_idx, row in enumerate(
            ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=ws.max_column), start=2
        ):
            is_totals_row = (row_idx == total_row_idx)
            for cell in row:
                cell.border    = border
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                if is_totals_row:
                    cell.fill = totals_fill
                    cell.font = totals_font

        # Auto-fit column widths
        for col_idx in range(1, ws.max_column + 1):
            col_letter = get_column_letter(col_idx)
            max_len = 0
            for row in ws.iter_rows(min_col=col_idx, max_col=col_idx):
                for cell in row:
                    try:
                        max_len = max(max_len, len(str(cell.value or "")))
                    except Exception:
                        pass
            ws.column_dimensions[col_letter].width = min(max_len + 4, 35)

    return output.getvalue()

# ─── Main UI ──────────────────────────────────────────────

uploaded_files = st.file_uploader(
    "Choose bill images...",
    type=["png", "jpg", "jpeg"],
    accept_multiple_files=True
)

if uploaded_files:
    total = len(uploaded_files)

    gemini_limit   = GEMINI_MAX_REQUESTS * GEMINI_BATCH_SIZE
    gemini_files   = uploaded_files[:gemini_limit]
    nemotron_files = uploaded_files[gemini_limit:]

    gemini_batches   = list(get_batches(gemini_files,   GEMINI_BATCH_SIZE))
    nemotron_batches = list(get_batches(nemotron_files, NEMOTRON_BATCH_SIZE))
    total_batches    = len(gemini_batches) + len(nemotron_batches)

    st.success(f"**{total} bills uploaded**")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.info(f"🔵 Gemini 2.5 Flash\n\n**{len(gemini_files)} bills**\n{len(gemini_batches)} requests")
    with col2:
        st.warning(f"🟠 Nemotron\n\n**{len(nemotron_files)} bills**\n{len(nemotron_batches)} requests")
    with col3:
        st.error(f"🔴 Groq (Fallback)\n\nOnly for failed bills")

    with st.expander("View Selected Files"):
        for file in uploaded_files:
            st.write(f"📁 {file.name}")

    if st.button("Start Processing"):
        st.write("---")
        all_results    = []
        groq_limit_hit = [False]
        progress_bar   = st.progress(0)
        batch_count    = 0

        def handle_result(result, file_name, model_name, batch_files_map=None):
            """Handles a single result — sends to Groq if failed or empty."""
            needs_groq = "Error" in result or has_empty_fields(result)

            if needs_groq and not groq_limit_hit[0]:
                source_file = batch_files_map.get(file_name) if batch_files_map else None
                if source_file:
                    st.warning(f"🔴 Sending to Groq fallback → {file_name}")
                    groq_result, groq_error = process_single_groq(source_file)
                    if groq_error:
                        if is_groq_rate_limit_error(groq_error):
                            groq_limit_hit[0] = True
                            st.error("🔴 Groq daily limit reached! Remaining failed bills will be skipped. Please continue tomorrow.")
                            return result
                        else:
                            st.error(f"🔴 Groq also failed for {file_name}: {groq_error}")
                            return {"S.NO.": "ERROR", "DESCRIPTION": f"All models failed for: {file_name}"}
                    else:
                        st.success(f"✅ Bill #{groq_result.get('S.NO.', '?')} — rescued by Groq")
                        return groq_result
                else:
                    return result
            elif needs_groq and groq_limit_hit[0]:
                st.error(f"⏭️ Skipping {file_name} — Groq limit already reached.")
                return result
            else:
                return result

        # ── Phase 1: Gemini ──────────────────────────────
        if gemini_batches:
            st.subheader("🔵 Phase 1 — Gemini 2.5 Flash")
            for batch_num, batch in enumerate(gemini_batches):
                file_names = ", ".join(f.name for f in batch)
                st.info(f"📤 Gemini Batch {batch_num + 1}/{len(gemini_batches)} → ({file_names})")

                results, error = process_batch_gemini(batch)
                file_map = {f.name: f for f in batch}

                if error:
                    st.error(f"⚠️ Gemini batch failed: {error}")
                    for f in batch:
                        failed = {"Error": error, "S.NO.": "ERROR", "DESCRIPTION": f"Gemini failed: {f.name}"}
                        final  = handle_result(failed, f.name, "Gemini", file_map)
                        all_results.append(final)
                else:
                    for i, result in enumerate(results):
                        fname = batch[i].name if i < len(batch) else "unknown"
                        final = handle_result(result, fname, "Gemini", file_map)
                        if "Error" not in final:
                            st.success(f"✅ Bill #{final.get('S.NO.', '?')} — Gemini")
                        all_results.append(final)

                batch_count += 1
                progress_bar.progress(batch_count / total_batches)
                if batch_num < len(gemini_batches) - 1:
                    st.warning("⏳ Waiting 5 seconds...")
                    time.sleep(5)

        # ── Phase 2: Nemotron ─────────────────────────────
        if nemotron_batches:
            st.subheader("🟠 Phase 2 — Nemotron (Free)")
            for batch_num, batch in enumerate(nemotron_batches):
                file_names = ", ".join(f.name for f in batch)
                st.info(f"📤 Nemotron Batch {batch_num + 1}/{len(nemotron_batches)} → ({file_names})")

                results, error = process_batch_nemotron(batch)
                file_map = {f.name: f for f in batch}

                if error:
                    st.error(f"⚠️ Nemotron batch failed: {error}")
                    for f in batch:
                        failed = {"Error": error, "S.NO.": "ERROR", "DESCRIPTION": f"Nemotron failed: {f.name}"}
                        final  = handle_result(failed, f.name, "Nemotron", file_map)
                        all_results.append(final)
                else:
                    for i, result in enumerate(results):
                        fname = batch[i].name if i < len(batch) else "unknown"
                        final = handle_result(result, fname, "Nemotron", file_map)
                        if "Error" not in final:
                            st.success(f"✅ Bill #{final.get('S.NO.', '?')} — Nemotron")
                        all_results.append(final)

                batch_count += 1
                progress_bar.progress(batch_count / total_batches)
                if batch_num < len(nemotron_batches) - 1:
                    st.warning("⏳ Waiting 5 seconds...")
                    time.sleep(5)

        # ── Final Summary & Download ──────────────────────
        if all_results:
            errors  = [r for r in all_results if "Error" in r or r.get("S.NO.") == "ERROR"]
            success = [r for r in all_results if r.get("S.NO.") != "ERROR"]

            st.write("---")
            st.success(f"🎉 Processing complete! {len(success)} bills extracted successfully.")
            if errors:
                st.warning(f"⚠️ {len(errors)} bill(s) could not be read by any model.")
            if groq_limit_hit[0]:
                st.error("🔴 Groq daily limit was reached. Please run again tomorrow for failed bills.")

            excel_data = save_to_excel(all_results)
            st.download_button(
                label="📥 Download Monthly Excel Sheet",
                data=excel_data,
                file_name="Monthly_Summary.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

st.write("Made by M-Ali Irtza")