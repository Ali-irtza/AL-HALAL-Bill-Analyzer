"""Synthetic example bills — no customer information or live AI calls."""
from datetime import datetime
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont

from bill_core import Extraction

SAMPLES = [
    {"S.NO.": "6101", "Date": "12.02.2026", "Emirate": "Dubai",
     "Flat Number": "Flat 303", "DESCRIPTION": "A/C servicing", "QTY": 1, "TOTAL IN AED": 180},
    {"S.NO.": "6102", "Date": "14.02.2026", "Emirate": "Ajman",
     "Flat Number": "Shop 5", "DESCRIPTION": "Refrigerator repair", "QTY": 2, "TOTAL IN AED": 320},
    {"S.NO.": "6103", "Date": "16.02.2026", "Emirate": "Sharjah",
     "Flat Number": "Flat 102", "DESCRIPTION": "Washing machine repair", "QTY": 1, "TOTAL IN AED": 150},
]


def sample_results():
    rows = []
    for number, sample in enumerate(SAMPLES):
        fields = dict(sample)
        if number == 2:
            # Intentionally incomplete demonstration of the review workflow.
            fields["TOTAL IN AED"] = None
        rows.append(Extraction(f"sample_bill_{sample['S.NO.']}.png", fields, "Demo fixture"))
    return rows


def sample_image(sample: dict) -> bytes:
    """Generate an original, clearly marked sample invoice."""
    canvas = Image.new("RGB", (810, 660), "#fffdf7")
    draw = ImageDraw.Draw(canvas)
    try:
        title = ImageFont.truetype("DejaVuSans-Bold.ttf", 30)
        regular = ImageFont.truetype("DejaVuSans.ttf", 24)
        bold = ImageFont.truetype("DejaVuSans-Bold.ttf", 24)
        small = ImageFont.truetype("DejaVuSans.ttf", 19)
    except OSError:
        title = regular = bold = small = ImageFont.load_default()
    draw.rounded_rectangle((24, 24, 786, 636), radius=8, outline="#536c70", width=2)
    draw.text((46, 45), "AL-HALAL  •  SERVICE BILL", font=title, fill="#163a45")
    draw.text((46, 95), "SYNTHETIC SAMPLE / NOT A REAL CUSTOMER BILL", font=small, fill="#95602b")
    draw.line((46, 135, 764, 135), fill="#a6b9b5", width=2)
    draw.text((46, 159), f"No. {sample['S.NO.']}", font=bold, fill="#a63329")
    draw.text((470, 159), sample["Date"], font=regular, fill="#163a45")
    draw.text((46, 219), "Area: " + sample["Emirate"], font=regular, fill="#163a45")
    draw.text((46, 259), sample["Flat Number"], font=regular, fill="#163a45")
    draw.rectangle((46, 324, 764, 374), fill="#e2edeb")
    draw.text((60, 337), "DESCRIPTION", font=bold, fill="#163a45")
    draw.text((600, 337), "QTY", font=bold, fill="#163a45")
    draw.text((60, 402), sample["DESCRIPTION"], font=regular, fill="#163a45")
    draw.text((613, 402), str(sample["QTY"]), font=regular, fill="#163a45")
    draw.line((46, 460, 764, 460), fill="#a6b9b5", width=2)
    subtotal = f"AED {sample['TOTAL IN AED']:.2f}"
    draw.text((365, 492), "SUBTOTAL", font=bold, fill="#163a45")
    draw.text((365, 531), subtotal, font=title, fill="#163a45")
    draw.text((46, 600), "Illustrative test data • not valid for payment", font=small, fill="#647575")
    buffer = BytesIO()
    canvas.save(buffer, format="PNG")
    return buffer.getvalue()
