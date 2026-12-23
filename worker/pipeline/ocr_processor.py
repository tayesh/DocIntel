"""Image preprocessing (OpenCV) + OCR engine (RapidOCR) for scans, photos & multi-page TIFFs.

Handles poor image quality:
  1. Converts to grayscale
  2. Estimates & corrects page tilt / skew (deskewing)
  3. Denoises sensor grain / JPEG artifacts
  4. Enhances uneven lighting / shadows via CLAHE local contrast equalization
  5. Runs RapidOCR (ONNX-based PaddleOCR — pure pip install, no Tesseract binary needed)
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageSequence
from rapidocr_onnxruntime import RapidOCR

from worker.pipeline.security_scanner import CorruptedFileError

_OCR_INSTANCE: RapidOCR | None = None


def _get_ocr_engine() -> RapidOCR:
    global _OCR_INSTANCE
    if _OCR_INSTANCE is None:
        _OCR_INSTANCE = RapidOCR()
    return _OCR_INSTANCE


@dataclass
class OcrPageResult:
    page_number: int
    total_pages: int
    text: str
    confidence: float
    skew_angle_deg: float
    image_bytes: bytes  # Kept in case low-confidence Vision fallback is needed


def _estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate document tilt angle (degrees) using foreground text bounding box."""
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Dilate horizontally to connect text characters into lines
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3))
    dilated = cv2.dilate(thresh, kernel, iterations=1)

    coords = np.column_stack(np.where(dilated > 0))
    if len(coords) < 100:
        return 0.0

    # minAreaRect returns angle in [-90, 0) or (0, 90] depending on OpenCV version
    # Swap (row, col) -> (x, y)
    xy_coords = coords[:, ::-1].astype(np.float32)
    rect = cv2.minAreaRect(xy_coords)
    angle = rect[-1]
    if angle < -45:
        angle = 90 + angle
    elif angle > 45:
        angle = angle - 90

    # Ignore extreme/spurious angles (> 15 deg) or negligible (< 0.4 deg)
    if abs(angle) < 0.4 or abs(angle) > 15.0:
        return 0.0
    return float(angle)


def preprocess_for_ocr(bgr_img: np.ndarray) -> tuple[np.ndarray, float]:
    """Clean noisy, shadowed, or tilted scans before OCR."""
    # Upscale small images slightly for sharper character recognition
    h, w = bgr_img.shape[:2]
    if max(h, w) < 1000:
        scale = 1200.0 / max(h, w)
        bgr_img = cv2.resize(bgr_img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

    gray = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY) if bgr_img.ndim == 3 else bgr_img

    # 1. Estimate skew and rotate back straight
    angle = _estimate_skew_angle(gray)
    if angle != 0.0:
        gh, gw = gray.shape[:2]
        center = (gw / 2.0, gh / 2.0)
        rot_mat = cv2.getRotationMatrix2D(center, angle, 1.0)
        gray = cv2.warpAffine(
            gray,
            rot_mat,
            (gw, gh),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=255,
        )

    # 2. Local contrast equalization (handles phone shadows / uneven lighting)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)

    # 3. Gentle denoise while preserving character edges
    denoised = cv2.fastNlMeansDenoising(enhanced, None, h=8, templateWindowSize=7, searchWindowSize=21)

    # 4. Mild unsharp mask to crisp up slightly blurred characters
    blur = cv2.GaussianBlur(denoised, (0, 0), 1.5)
    sharpened = cv2.addWeighted(denoised, 1.35, blur, -0.35, 0)

    # Return 3-channel BGR image for RapidOCR
    return cv2.cvtColor(sharpened, cv2.COLOR_GRAY2BGR), angle


def _sort_ocr_lines(raw_results: list) -> tuple[str, float]:
    """Sort RapidOCR detections into natural top-to-bottom, left-to-right reading order."""
    if not raw_results:
        return "", 0.0

    # Each entry: [bbox (4 points), text, score]
    enriched = []
    scores = []
    for item in raw_results:
        bbox, text, score = item[0], str(item[1]).strip(), float(item[2])
        if not text:
            continue
        ys = [pt[1] for pt in bbox]
        xs = [pt[0] for pt in bbox]
        y_center = sum(ys) / 4.0
        x_left = min(xs)
        line_h = max(ys) - min(ys)
        enriched.append((y_center, x_left, line_h, text))
        scores.append(score)

    if not enriched:
        return "", 0.0

    enriched.sort(key=lambda r: r[0])

    # Group detections that sit on roughly the same horizontal line
    lines: list[list[tuple[float, str]]] = []
    current_y = enriched[0][0]
    current_tol = max(14.0, enriched[0][2] * 0.65)
    current_line: list[tuple[float, str]] = []

    for y_c, x_l, l_h, txt in enriched:
        if abs(y_c - current_y) <= current_tol:
            current_line.append((x_l, txt))
        else:
            current_line.sort(key=lambda t: t[0])
            lines.append(current_line)
            current_line = [(x_l, txt)]
            current_y = y_c
            current_tol = max(14.0, l_h * 0.65)
    if current_line:
        current_line.sort(key=lambda t: t[0])
        lines.append(current_line)

    formatted_lines = ["   ".join(txt for _, txt in line) for line in lines]
    avg_conf = sum(scores) / len(scores) if scores else 0.0
    return "\n".join(formatted_lines), round(avg_conf, 4)


def run_ocr_on_image_bytes(image_bytes: bytes, page_number: int = 1, total_pages: int = 1) -> OcrPageResult:
    """Run OpenCV preprocessing + RapidOCR on raw PNG/JPG bytes."""
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        raise CorruptedFileError("CORRUPTED_FILE", "Unable to decode image bytes for OCR.")

    cleaned_bgr, skew_angle = preprocess_for_ocr(bgr)
    engine = _get_ocr_engine()

    # Run OCR on cleaned image; if confidence is low, also try original and pick better
    raw_cleaned, _ = engine(cleaned_bgr)
    text_cleaned, conf_cleaned = _sort_ocr_lines(raw_cleaned or [])

    if conf_cleaned < 0.78 or len(text_cleaned) < 40:
        raw_orig, _ = engine(bgr)
        text_orig, conf_orig = _sort_ocr_lines(raw_orig or [])
        if (len(text_orig) > len(text_cleaned) and conf_orig >= conf_cleaned - 0.05) or conf_orig > conf_cleaned + 0.05:
            return OcrPageResult(
                page_number=page_number,
                total_pages=total_pages,
                text=text_orig,
                confidence=conf_orig,
                skew_angle_deg=skew_angle,
                image_bytes=image_bytes,
            )

    return OcrPageResult(
        page_number=page_number,
        total_pages=total_pages,
        text=text_cleaned,
        confidence=conf_cleaned,
        skew_angle_deg=skew_angle,
        image_bytes=image_bytes,
    )


def process_image_file(file_path: Path) -> list[OcrPageResult]:
    """Process JPG, PNG, or multi-page TIFF file into OCR results per page/frame."""
    try:
        img = Image.open(file_path)
    except Exception as exc:
        raise CorruptedFileError("CORRUPTED_FILE", f"Failed to open image file: {exc}") from exc

    frames_bytes: list[bytes] = []
    try:
        for frame in ImageSequence.Iterator(img):
            rgb = frame.convert("RGB")
            buf = BytesIO()
            rgb.save(buf, format="PNG")
            frames_bytes.append(buf.getvalue())
    except Exception as exc:
        raise CorruptedFileError("CORRUPTED_FILE", f"Corrupted image frame data: {exc}") from exc
    finally:
        img.close()

    if not frames_bytes:
        raise CorruptedFileError("CORRUPTED_FILE", "Image contains 0 readable frames.")

    total = len(frames_bytes)
    results: list[OcrPageResult] = []
    for idx, frame_png in enumerate(frames_bytes, start=1):
        results.append(run_ocr_on_image_bytes(frame_png, page_number=idx, total_pages=total))
    return results
