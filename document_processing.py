"""Extract and normalize synthetic packet text, preserving page boundaries."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pymupdf
from fastapi import HTTPException

MAX_BYTES = 5_000_000
MAX_PAGES = 10
MAX_TEXT = 40_000
OCR_SETUP = (
    "Tesseract OCR is unavailable. Install Tesseract with English language data "
    "and add it to PATH, or use a text PDF or UTF-8 TXT transcription."
)
SIGNATURES = {
    ".png": b"\x89PNG\r\n\x1a\n",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
}


def tesseract_command():
    configured = os.getenv("CASELEAF_TESSERACT")
    if configured:
        return shutil.which(configured)
    command = shutil.which("tesseract")
    if command or os.name != "nt":
        return command

    local = os.getenv("LOCALAPPDATA")
    roots = [Path(local) / "Programs"] if local else []
    for name in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        root = os.getenv(name)
        if root:
            roots.append(Path(root))
    for root in dict.fromkeys(roots):
        command = shutil.which(str(root / "Tesseract-OCR" / "tesseract.exe"))
        if command:
            return command
    return None


def ocr_health():
    command = tesseract_command()
    if not command:
        return dict(available=False, detail=OCR_SETUP)
    try:
        result = subprocess.run(
            [command, "--list-langs"], capture_output=True, text=True,
            timeout=5, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return dict(available=False, detail="Tesseract could not start. Check your local installation.")
    if "eng" not in (line.strip() for line in result.stdout.splitlines()):
        return dict(available=False, detail="Tesseract is installed but English language data (eng) is unavailable.")
    return dict(available=True, detail="Tesseract is available with English language data.")


def normalize(text):
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def validate_text(text):
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", text):
        raise HTTPException(400, "Use readable text without binary control characters.")


def page_result(page, method, text="", warning=None):
    return dict(page=page, method=method, text=normalize(text.replace("\f", "\n")), warning=warning)


def scan_page(page, number, command):
    if not command:
        return page_result(number, "Unavailable", warning=OCR_SETUP)
    scale = min(2.5, 2400 / max(page.rect.width, page.rect.height))
    image = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY)
    try:
        result = subprocess.run(
            [command, "stdin", "stdout", "-l", "eng", "--psm", "6"],
            input=image.tobytes("png"),
            capture_output=True,
            timeout=20,
            check=True,
        )
    except OSError:
        return page_result(number, "Unavailable", warning=OCR_SETUP)
    except subprocess.TimeoutExpired:
        return page_result(number, "Unavailable", warning="OCR timed out. Try a clearer scan or a TXT transcription.")
    except subprocess.CalledProcessError:
        return page_result(number, "Unavailable", warning="OCR failed. Check the English language data with tesseract --list-langs, or use a TXT transcription.")
    text = result.stdout.decode("utf-8").strip()
    warning = None if text else "OCR found no text. Try a clearer scan or transcribe this page."
    return page_result(number, "Tesseract OCR", text, warning)


def extract_pages(raw, extension):
    if not raw:
        raise HTTPException(400, "Choose a non-empty document.")
    if extension == ".txt":
        text = raw.decode("utf-8-sig")
        validate_text(text)
        return [page_result(1, "Plain text", text)]
    if extension == ".pdf":
        matches = b"%PDF-" in raw[:1024]
    elif extension in SIGNATURES:
        matches = raw.startswith(SIGNATURES[extension])
    else:
        raise HTTPException(400, "Choose PDF, JPG, PNG or UTF-8 TXT.")
    if not matches:
        raise HTTPException(400, "The file contents do not match the filename extension.")

    filetype = "jpeg" if extension in (".jpg", ".jpeg") else extension[1:]
    with pymupdf.open(stream=raw, filetype=filetype) as document:
        if document.is_pdf != (extension == ".pdf"):
            raise HTTPException(400, "The file contents do not match the filename extension.")
        if document.needs_pass or not 1 <= len(document) <= MAX_PAGES:
            raise HTTPException(400, "Use an unlocked file with 1 to 10 pages.")
        if extension != ".pdf":
            image = document[0].get_image_info()[0]
            if image["width"] * image["height"] > 25_000_000:
                raise HTTPException(400, "Use an image with at most 25 megapixels.")
        command = tesseract_command()
        pages = []
        for number, page in enumerate(document, 1):
            text = page.get_text(sort=True)
            if text.strip():
                pages.append(page_result(number, "PDF text", text))
            else:
                pages.append(scan_page(page, number, command))
        return pages


def checked_body(texts):
    for text in texts:
        validate_text(text)
        if "\f" in text:
            raise HTTPException(400, "Use separate page fields to preserve page breaks.")
    body = "\f".join(normalize(text) for text in texts)
    if not body.strip() or len(body) > MAX_TEXT:
        raise HTTPException(400, "Use readable text with 1 to 40,000 characters total.")
    return body
