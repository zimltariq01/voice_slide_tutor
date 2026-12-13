# Step 2: read slides from PDF or PPTX.
# Each slide becomes a dict: {"title": str, "text": str, "image": png bytes or None}
# If a slide is only a picture (scanned/exported slides), we read its text with OCR (Tesseract).
import hashlib
import io
import os
import shutil
import subprocess
import tempfile

import pymupdf                    # PyMuPDF
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

import config


def load_slides(file_name, data, progress=None):
    """Pick the right reader by file type. progress(done, total) is optional."""
    if file_name.lower().endswith(".pdf"):
        return read_pdf(data, progress)
    return read_pptx(data, progress)


def first_line(text, fallback):
    for line in text.splitlines():
        if line.strip():
            return line.strip()[:80]
    return fallback


def few_words(text):
    return len(text.split()) < config.OCR_MIN_WORDS


# ---------- OCR (free, local: Tesseract) ----------

def ocr_available():
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def ocr_image(png_bytes):
    """Read text from a picture. Results are cached on disk, so each image is read only once."""
    cache_dir = os.path.join(config.DATA_DIR, "ocr_cache")
    os.makedirs(cache_dir, exist_ok=True)
    key = hashlib.md5(png_bytes + config.OCR_LANG.encode()).hexdigest()
    cache_file = os.path.join(cache_dir, key + ".txt")
    if os.path.exists(cache_file):
        with open(cache_file, encoding="utf-8") as f:
            return f.read()
    if not ocr_available():
        return ""
    import pytesseract
    from PIL import Image
    image = Image.open(io.BytesIO(png_bytes)).convert("L")   # grayscale = faster, cleaner
    text = pytesseract.image_to_string(image, lang=config.OCR_LANG)
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    with open(cache_file, "w", encoding="utf-8") as f:
        f.write(text)
    return text


def pdf_pages_to_png(pdf_bytes, dpi):
    """Turn every PDF page into a PNG picture."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    return [page.get_pixmap(dpi=dpi).tobytes("png") for page in doc]


# ---------- PDF ----------

def read_pdf(data, progress=None):
    doc = pymupdf.open(stream=data, filetype="pdf")
    slides = []
    for n, page in enumerate(doc):
        text = page.get_text().strip()
        image = page.get_pixmap(dpi=config.SLIDE_DPI).tobytes("png")
        if few_words(text):  # picture-only page: use OCR on a sharper render
            sharp = page.get_pixmap(dpi=config.OCR_DPI).tobytes("png")
            ocr_text = ocr_image(sharp)
            if len(ocr_text.split()) > len(text.split()):
                text = ocr_text
        slides.append({"title": first_line(text, f"Slide {n + 1}"), "text": text, "image": image})
        if progress:
            progress(n + 1, len(doc))
    return slides


# ---------- PPTX ----------

def shape_text(shape, slide_area):
    """Get text from a shape: text boxes, tables, groups, and OCR on big pictures."""
    parts = []
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        for s in shape.shapes:
            parts += shape_text(s, slide_area)
    if shape.has_text_frame and shape.text_frame.text.strip():
        parts.append(shape.text_frame.text.strip())
    if getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE and shape.width and shape.height:
        # only OCR big pictures (screenshots of text, diagrams); skip small logos/icons
        if shape.width * shape.height > config.OCR_MIN_PICTURE_SHARE * slide_area:
            try:
                ocr_text = ocr_image(shape.image.blob)
                if ocr_text:
                    parts.append(ocr_text)
            except Exception:
                pass
    return parts


def find_libreoffice():
    """LibreOffice is optional. It lets us show PPTX slides as pictures."""
    for name in ["soffice", "libreoffice",
                 r"C:\Program Files\LibreOffice\program\soffice.exe",
                 "/Applications/LibreOffice.app/Contents/MacOS/soffice"]:
        path = shutil.which(name) or (name if os.path.exists(name) else None)
        if path:
            return path
    return None


def pptx_to_images(data):
    """Convert PPTX -> PDF -> PNGs with LibreOffice. Returns [] if not possible."""
    soffice = find_libreoffice()
    if not soffice:
        return []
    try:
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "slides.pptx")
            with open(src, "wb") as f:
                f.write(data)
            subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, src],
                           check=True, timeout=180, capture_output=True)
            with open(os.path.join(tmp, "slides.pdf"), "rb") as f:
                return pdf_pages_to_png(f.read(), config.SLIDE_DPI)
    except Exception:
        return []


def read_pptx(data, progress=None):
    prs = Presentation(io.BytesIO(data))
    slide_area = (prs.slide_width or 1) * (prs.slide_height or 1)
    images = pptx_to_images(data)
    slides = []
    total = len(prs.slides)
    for n, slide in enumerate(prs.slides):
        parts = []
        for shape in slide.shapes:
            parts += shape_text(shape, slide_area)
        text = "\n".join(parts)
        image = images[n] if n < len(images) else None
        if few_words(text) and image:  # still almost no text: OCR the whole slide picture
            ocr_text = ocr_image(image)
            if len(ocr_text.split()) > len(text.split()):
                text = ocr_text
        # speaker notes help the teacher explain better
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                text += "\nSpeaker notes: " + notes
        title_shape = slide.shapes.title
        title = title_shape.text.strip() if title_shape is not None and title_shape.text.strip() else first_line(text, f"Slide {n + 1}")
        slides.append({"title": title, "text": text, "image": image})
        if progress:
            progress(n + 1, total)
    return slides
