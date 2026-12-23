"""Generate raster invoice images & image-only scanned PDFs.

Produces:
  1. 06_scanned_invoice.pdf     - Image-only PDF (NO selectable text! Must use OCR)
  2. 07_receipt_clean.png       - Crisp PNG receipt/invoice image
  3. 08_receipt_noisy_skewed.jpg- Poor-quality phone-photo style JPG (tilted, noisy, shadowed, blurred)
  4. 09_multipage_scan.tiff     - 2-page scanned TIFF document
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from datasets import (
    CLEAN_PNG_RECEIPT,
    MULTIPAGE_TIFF_INVOICE,
    NOISY_JPG_RECEIPT,
    SCANNED_PDF_INVOICE,
)

CURRENCY_SYMBOLS = {"USD": "$", "EUR": "EUR ", "GBP": "GBP "}


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a crisp TrueType font on Windows/Linux/macOS with safe fallback."""
    candidates = (
        ["arialbd.ttf", "calibrib.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"]
        if bold
        else ["arial.ttf", "calibri.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _fmt(amount: float | None, currency: str) -> str:
    if amount is None:
        return "—"
    sym = CURRENCY_SYMBOLS.get(currency, f"{currency} ")
    return f"{sym}{amount:,.2f}"


def render_invoice_image(
    invoice: dict[str, Any],
    *,
    width: int = 1240,
    height: int = 1650,
    line_items_override: list[dict[str, Any]] | None = None,
    show_totals: bool = True,
    page_footer: str = "Page 1 of 1",
) -> Image.Image:
    """Render an invoice onto a white raster PIL Image (looks like a printed page)."""
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)

    f_title = _load_font(40, bold=True)
    f_h2 = _load_font(28, bold=True)
    f_bold = _load_font(24, bold=True)
    f_body = _load_font(22, bold=False)
    f_small = _load_font(19, bold=False)

    margin = 85
    currency = invoice.get("currency") or "USD"

    # Header banner
    draw.rectangle([margin, 70, width - margin, 185], fill=(30, 41, 59))
    draw.text((margin + 24, 92), invoice["supplier_name"], fill=(255, 255, 255), font=f_title)
    draw.text((margin + 24, 144), "COMMERCIAL INVOICE / RECEIPT", fill=(203, 213, 225), font=f_small)

    # Metadata
    y = 225
    draw.text((margin, y), f"Bill To: {invoice.get('customer_name') or 'N/A'}", fill=(15, 23, 42), font=f_bold)
    draw.text((margin, y + 36), f"Invoice Number: {invoice.get('invoice_number') or 'N/A'}", fill=(15, 23, 42), font=f_body)
    draw.text((margin, y + 70), f"Invoice Date:   {invoice.get('invoice_date') or 'N/A'}", fill=(15, 23, 42), font=f_body)
    draw.text((margin, y + 104), f"Currency:       {currency}", fill=(15, 23, 42), font=f_body)

    # Table header
    y = 395
    draw.rectangle([margin, y, width - margin, y + 48], fill=(226, 232, 240))
    draw.text((margin + 16, y + 10), "Description", fill=(15, 23, 42), font=f_bold)
    draw.text((width - 490, y + 10), "Qty", fill=(15, 23, 42), font=f_bold)
    draw.text((width - 390, y + 10), "Unit Price", fill=(15, 23, 42), font=f_bold)
    draw.text((width - 220, y + 10), "Amount", fill=(15, 23, 42), font=f_bold)

    # Line items
    items = line_items_override if line_items_override is not None else invoice["line_items"]
    y += 66
    for item in items:
        draw.text((margin + 16, y), str(item["description"]), fill=(15, 23, 42), font=f_body)
        draw.text((width - 485, y), str(item["quantity"]), fill=(15, 23, 42), font=f_body)
        draw.text((width - 390, y), _fmt(item["unit_price"], currency), fill=(15, 23, 42), font=f_body)
        draw.text((width - 220, y), _fmt(item["amount"], currency), fill=(15, 23, 42), font=f_body)
        draw.line([margin, y + 38, width - margin, y + 38], fill=(226, 232, 240), width=2)
        y += 52

    # Totals
    if show_totals:
        y += 36
        draw.text((width - 450, y), "Subtotal:", fill=(15, 23, 42), font=f_bold)
        draw.text((width - 240, y), _fmt(invoice.get("subtotal"), currency), fill=(15, 23, 42), font=f_body)

        y += 42
        draw.text((width - 450, y), "Tax:", fill=(15, 23, 42), font=f_bold)
        draw.text((width - 240, y), _fmt(invoice.get("tax"), currency), fill=(15, 23, 42), font=f_body)

        y += 50
        draw.rectangle([width - 470, y - 8, width - margin, y + 48], fill=(15, 23, 42))
        draw.text((width - 450, y + 4), "TOTAL:", fill=(255, 255, 255), font=f_h2)
        draw.text((width - 260, y + 4), _fmt(invoice.get("total"), currency), fill=(255, 255, 255), font=f_h2)
    else:
        y += 30
        draw.text((margin + 16, y), "(Continued on next page...)", fill=(100, 116, 139), font=f_small)

    # Footer
    draw.text((margin, height - 90), page_footer, fill=(100, 116, 139), font=f_small)
    return img


def apply_scan_degradation(
    img: Image.Image,
    *,
    angle_deg: float = -3.2,
    noise_sigma: float = 28.0,
    blur_radius: float = 0.9,
    add_shadow: bool = True,
) -> Image.Image:
    """Simulate a messy phone photo or low-quality flatbed scan."""
    w, h = img.size

    # 1. Slight tilt / skew (like a paper placed crookedly on a scanner)
    degraded = img.rotate(angle_deg, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(235, 233, 228))

    # 2. Uneven lighting / paper shadow across the page
    if add_shadow:
        shadow = Image.new("L", (120, 160), 255)
        s_draw = ImageDraw.Draw(shadow)
        for x in range(120):
            # Darker on the right side to simulate phone shadow
            val = int(255 - (x / 120.0) * 65)
            s_draw.line([(x, 0), (x, 160)], fill=val)
        shadow_full = shadow.resize((w, h), resample=Image.Resampling.BICUBIC).convert("RGB")
        degraded = Image.blend(degraded, shadow_full, alpha=0.22)

    # 3. Slight camera defocus blur
    if blur_radius > 0:
        degraded = degraded.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    # 4. Film/sensor Gaussian noise
    if noise_sigma > 0:
        noise = Image.effect_noise((w, h), noise_sigma).convert("RGB")
        degraded = Image.blend(degraded, noise, alpha=0.14)

    # 5. Lower contrast slightly
    degraded = ImageEnhance.Contrast(degraded).enhance(0.85)
    return degraded


def save_image_as_scanned_pdf(img: Image.Image, output_path: Path) -> None:
    """Embed a rasterized image into a PDF so it contains ZERO selectable text."""
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=82)
    buf.seek(0)

    c = canvas.Canvas(str(output_path), pagesize=letter)
    page_w, page_h = letter
    c.drawImage(ImageReader(buf), 0, 0, width=page_w, height=page_h)
    c.showPage()
    c.save()


def generate_all_images_and_scans(pdf_dir: Path, img_dir: Path) -> dict[str, Any]:
    pdf_dir.mkdir(parents=True, exist_ok=True)
    img_dir.mkdir(parents=True, exist_ok=True)

    # 1. Scanned PDF (image-only, mild scanner grain + slight tilt)
    scanned_img = render_invoice_image(SCANNED_PDF_INVOICE, page_footer="Scanned Copy — Page 1 of 1")
    scanned_img = apply_scan_degradation(scanned_img, angle_deg=1.4, noise_sigma=16.0, blur_radius=0.4, add_shadow=False)
    save_image_as_scanned_pdf(scanned_img, pdf_dir / "06_scanned_invoice.pdf")

    # 2. Clean PNG receipt
    clean_png = render_invoice_image(CLEAN_PNG_RECEIPT, page_footer="Digital Receipt Image")
    clean_png.save(img_dir / "07_receipt_clean.png", format="PNG")

    # 3. Poor-quality noisy/skewed/shadowed JPG receipt
    noisy_jpg = render_invoice_image(NOISY_JPG_RECEIPT, page_footer="Mobile Camera Capture")
    noisy_jpg = apply_scan_degradation(noisy_jpg, angle_deg=-3.6, noise_sigma=34.0, blur_radius=1.0, add_shadow=True)
    noisy_jpg.save(img_dir / "08_receipt_noisy_skewed.jpg", format="JPEG", quality=52)

    # 4. Multi-page TIFF scan (2 pages: items split across page 1 and page 2)
    tiff_p1 = render_invoice_image(
        MULTIPAGE_TIFF_INVOICE,
        line_items_override=MULTIPAGE_TIFF_INVOICE["line_items"][:2],
        show_totals=False,
        page_footer="Multi-Page TIFF Scan — Page 1 of 2",
    )
    tiff_p2 = render_invoice_image(
        MULTIPAGE_TIFF_INVOICE,
        line_items_override=MULTIPAGE_TIFF_INVOICE["line_items"][2:],
        show_totals=True,
        page_footer="Multi-Page TIFF Scan — Page 2 of 2",
    )
    tiff_p1 = apply_scan_degradation(tiff_p1, angle_deg=1.1, noise_sigma=15.0, blur_radius=0.3, add_shadow=False)
    tiff_p2 = apply_scan_degradation(tiff_p2, angle_deg=-0.9, noise_sigma=15.0, blur_radius=0.3, add_shadow=False)
    tiff_p1.save(
        img_dir / "09_multipage_scan.tiff",
        format="TIFF",
        save_all=True,
        append_images=[tiff_p2],
        compression="tiff_deflate",
    )

    return {
        "pdfs/06_scanned_invoice.pdf": {
            "category": "scanned_pdf",
            "purpose": "Image-only PDF (no selectable text -> forces OCR); also has EUR 40 mismatch vs Excel ledger",
            "expected_status": "completed",
            "expected_needs_review": True,
            "expected_errors": ["CROSS_VERIFY_EXCEL_MISMATCH"],
            "expected_data": SCANNED_PDF_INVOICE,
        },
        "images/07_receipt_clean.png": {
            "category": "image_png",
            "purpose": "Clean high-contrast PNG receipt for baseline OCR accuracy",
            "expected_status": "completed",
            "expected_needs_review": False,
            "expected_errors": [],
            "expected_data": CLEAN_PNG_RECEIPT,
        },
        "images/08_receipt_noisy_skewed.jpg": {
            "category": "image_jpg_noisy",
            "purpose": "Tilted, shadowed, blurred, low-quality JPG testing OpenCV preprocessing + OCR",
            "expected_status": "completed",
            "expected_needs_review": False,
            "expected_errors": [],
            "expected_data": NOISY_JPG_RECEIPT,
        },
        "images/09_multipage_scan.tiff": {
            "category": "image_tiff_multipage",
            "purpose": "2-page TIFF invoice testing multi-frame TIFF OCR and line-item aggregation across pages",
            "expected_status": "completed",
            "expected_needs_review": False,
            "expected_errors": [],
            "expected_data": MULTIPAGE_TIFF_INVOICE,
        },
    }


if __name__ == "__main__":
    base = Path(__file__).resolve().parents[2] / "data"
    generate_all_images_and_scans(base / "pdfs", base / "images")
    print(f"Generated scanned PDF and images in {base}")
