# AL-HALAL Bill Analyzer

**Turn service-bill images into reviewable, Excel-ready monthly accounts.**

![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-Application-FF4B4B?logo=streamlit&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)
![Tests](https://github.com/Ali-irtza/AL-HALAL-Bill-Analyzer/actions/workflows/ci.yml/badge.svg)

An intelligent document processing application originally built for an A/C and refrigerator repair shop in the UAE. The business previously paid someone to transcribe handwritten bills into spreadsheets. Instead of entering every field manually, the application extracts invoice data with vision-language models, gives the operator a review queue, and generates a formatted Excel workbook.

The included **sample workspace runs without API keys**. It uses fabricated invoices and pre-filled extraction results, so you can evaluate the review and export workflow without sending any data to a model.

| Input | Output |
| --- | --- |
| ![Synthetic service bill](docs/sample_bill.png) | [Download synthetic example workbook](docs/sample_output.xlsx) |

## What it does

- Accepts multiple JPEG or PNG bills, validates their image format and size, and strips image metadata during normalization.
- Routes bills through configured Gemini, OpenRouter and Groq vision providers. Unreadable results, malformed output and failed requests can move to the next available provider.
- Requires one indexed result per source image so a malformed batch cannot silently drop or misalign bills.
- Gives users an editable review table. Missing amounts, invalid dates, invalid quantities and duplicate bill IDs are flagged.
- Calculates the shop's 5% VAT convention with decimal currency arithmetic, not binary floating-point rounding.
- Creates a styled workbook with ready bills sorted by number, a totals row, a separate Review sheet and an Extraction Log. Flagged bills do not contribute to totals.
- Runs a no-key sample workspace by default; live uploads must be explicitly enabled by the operator.

## Architecture

```mermaid
flowchart TD
    A["Invoice images"] --> B["Validate and normalize"]
    B --> C["Gemini vision"]
    C -->|Incomplete or unavailable| D["OpenRouter vision"]
    D -->|Incomplete or unavailable| E["Groq vision"]
    C -->|Valid result| F["Field validation"]
    D -->|Valid result| F
    E --> F
    G["Synthetic sample fixtures"] --> F
    F --> H["Editable review table"]
    H --> I["Duplicate detection + decimal VAT"]
    I --> J["Monthly Bills"]
    I --> K["Review + Extraction Log"]
```

The provider layer is independent from the Streamlit UI and Excel export. Only configured providers are invoked, with bounded requests per run. A provider's model or authentication failure does not stop other providers from handling the remaining images. A failed upload or extraction still produces a review row.

## Try it locally

Requires Python 3.11 or 3.12.

```bash
git clone https://github.com/Ali-irtza/AL-HALAL-Bill-Analyzer.git
cd AL-HALAL-Bill-Analyzer
python -m venv .venv
# Activate it: Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
streamlit run final_model.py
```

Open the URL printed by Streamlit. The sample workspace starts automatically. Try correcting the missing subtotal of bill 6103 to 150 AED, then download the updated workbook. The sample includes three fabricated bills: two initially ready, one intentionally awaiting review.

### Live extraction (optional)

Copy `.streamlit/secrets.example.toml` to `.streamlit/secrets.toml` and configure at least one key. Alternatively, supply environment variables. **Never commit credentials.**

```toml
ALLOW_LIVE_UPLOADS = true
GEMINI_API_KEY = "your-key"
OPENROUTER_API_KEY = ""
GROQ_API_KEY = ""
```

The configured model identifiers can be overridden with `GEMINI_MODEL`, `OPENROUTER_MODEL` and `GROQ_MODEL`. Provider availability, quotas and costs can change; check your provider's dashboard. The request budgets in code are application limits, not guaranteed free-tier allowances.

Select **Process my bills**, upload the documents, confirm permission to send their contents to the available providers, and start processing. Verify extracted values against the source images before using the workbook. The app is not an accounting or tax compliance tool.

## Excel workbook

| Field | Meaning |
| --- | --- |
| S.NO., Date | Bill identifier and issue date |
| Emirate, Flat Number | Service location |
| DESCRIPTION, QTY | Repair category and quantity |
| UNIT PRICE, TOTAL IN AED | Pre-VAT subtotal (UNIT PRICE mirrors the subtotal to preserve the original shop spreadsheet format) |
| 5% VAT, TOTAL IN COST | Calculated VAT and final total |

**Monthly Bills** contains only rows with complete, valid fields and unique bill numbers, plus totals. **Review** retains flagged or incomplete rows without inventing missing values. **Extraction Log** records the source, provider, bill number and review status. Text is exported as literal cell content rather than interpreted as formulas.

## Testing

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests cover malformed JSON and index matching, request limits, fallback routing, duplicate IDs, invalid money and quantities, exact VAT rounding, workbook content, spreadsheet formula injection, image normalization, and the no-key Streamlit startup. The test suite uses synthetic data and mocked provider responses; it does not require API keys or claim real-world OCR accuracy.

A GitHub Actions workflow runs the suite on Python 3.11 and 3.12.

## Deployment

### Streamlit Community Cloud

Use this repository, branch `master`, and entrypoint `final_model.py` when creating the app. The public sample workspace needs no secrets. To enable live uploads in a trusted environment, configure the secrets described above. Public hosting without live credentials is intentional: it prevents anonymous users from spending operator API quotas.

### Docker

```bash
docker build -t alhalal-bills .
docker run --rm -p 8501:8501 alhalal-bills
```

Open `http://localhost:8501`. For authorized live use, pass credentials and `ALLOW_LIVE_UPLOADS=true` through a secure environment configuration at runtime. Do not bake keys into the image.

## Repository layout

```text
final_model.py          Streamlit interface
bill_core.py            Extraction routing, validation, VAT, Excel generation
providers.py            Vision APIs and upload normalization
demo.py                 Synthetic invoices and sample extraction results
tests/                  Unit and application smoke tests
docs/                   Example invoice and workbook
.streamlit/             Theme and safe secrets template
.github/workflows/      CI
Dockerfile              Container deployment
```

## Limitations and privacy

- This implementation is tailored to the original AL-HALAL service-bill layout. Other invoice formats may require a different extraction prompt and schema.
- Ambiguous handwriting can produce incorrect values even if they pass field validation. Check every row against the original bill.
- When live extraction is enabled, invoice content is transmitted to configured third-party services. Obtain appropriate authorization and review their data handling terms. The public demo uses only fabricated data.
- The 5% calculation is the original project's spreadsheet convention, not a universal tax rule.

## Author

**Ali Irtza** — [GitHub](https://github.com/Ali-irtza)

Licensed under the [MIT License](LICENSE).
