"""Turn uploaded PDFs, text files or photos into a list of page texts."""
import re

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .vision import IMAGE_EXTENSIONS, ImageError, prepare_image, transcribe

MAX_PAGES = 1500
TXT_PAGE_CHARS = 3000
MAX_PHOTOS = 15          # photos per upload
MAX_SCANNED_PAGES = 30   # scanned PDF pages read per upload
MAX_PHOTO_MB = 15


class DocumentError(Exception):
    pass


def _clean(text):
    text = (text or "").replace("\x00", "")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract_files(files, kind="book"):
    """Read one PDF/text file, or several photos. Returns (pages, scanned). Raises DocumentError."""
    files = [f for f in files if f]
    if not files:
        raise DocumentError("Choose a file or some photos to upload.")
    names = [(f.name or "").lower() for f in files]
    if all(n.endswith(IMAGE_EXTENSIONS) for n in names):
        return _read_photos(files, kind), True
    if len(files) > 1:
        raise DocumentError("Upload one PDF or text file at a time, or several photos.")
    return extract_pages(files[0], kind)


def _read_photos(files, kind):
    if len(files) > MAX_PHOTOS:
        raise DocumentError(f"Upload up to {MAX_PHOTOS} photos at a time.")
    jpegs = []
    for f in files:
        if f.size > MAX_PHOTO_MB * 1024 * 1024:
            raise DocumentError(f"Each photo can be up to {MAX_PHOTO_MB} MB.")
        try:
            jpegs.append(prepare_image(f.read()))
        except ImageError as exc:
            raise DocumentError(str(exc)) from exc
    return [_clean(t) for t in transcribe(jpegs, kind)]


def _largest_image(page):
    try:
        images = list(page.images)
    except Exception:  # pypdf raises many types for odd image encodings
        return None
    if not images:
        return None
    return max(images, key=lambda im: len(im.data)).data


def extract_pages(uploaded, kind="book"):
    """Return (pages, scanned): one string per page. Raises DocumentError with a friendly message."""
    name = (uploaded.name or "").lower()
    if name.endswith(".pdf"):
        head = uploaded.read(5)
        uploaded.seek(0)
        if head != b"%PDF-":
            raise DocumentError("That file isn't a real PDF.")
        try:
            reader = PdfReader(uploaded)
            if reader.is_encrypted:
                raise DocumentError("This PDF is password-protected. Please upload an unlocked copy.")
            if len(reader.pages) > MAX_PAGES:
                raise DocumentError(f"That PDF has more than {MAX_PAGES} pages. Upload the chapters you need.")
            pages = [_clean(p.extract_text()) for p in reader.pages]
            empty = [i for i, t in enumerate(pages) if len(t) < 20]
            scanned = False
            # Pages without selectable text are usually scans: read their picture instead.
            if empty and len(empty) > len(pages) // 2:
                if len(empty) > MAX_SCANNED_PAGES:
                    raise DocumentError(f"This looks like a scanned PDF with {len(empty)} pages. I can read up to "
                                        f"{MAX_SCANNED_PAGES} scanned pages at a time: upload a chapter.")
                jpegs, where = [], []
                for i in empty:
                    data = _largest_image(reader.pages[i])
                    if data:
                        try:
                            jpegs.append(prepare_image(data))
                            where.append(i)
                        except ImageError:
                            continue
                if jpegs:
                    for i, text in zip(where, transcribe(jpegs, kind)):
                        pages[i] = _clean(text)
                    scanned = True
        except DocumentError:
            raise
        except (PdfReadError, ValueError, KeyError, TypeError) as exc:
            raise DocumentError("I couldn't read that PDF. Try exporting it again or upload a .txt file.") from exc
        if not any(pages):
            raise DocumentError("I couldn't find any text in this PDF. Try photos of the pages instead.")
        return pages, scanned
    if name.endswith((".txt", ".md")):
        raw = uploaded.read()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        text = _clean(text)
        if not text:
            raise DocumentError("That file is empty.")
        # Split plain text into "pages" of about TXT_PAGE_CHARS characters, on paragraph breaks.
        pages, current = [], ""
        for para in text.split("\n\n"):
            if current and len(current) + len(para) > TXT_PAGE_CHARS:
                pages.append(current.strip())
                current = ""
            current += para + "\n\n"
        if current.strip():
            pages.append(current.strip())
        return pages, False
    raise DocumentError("Please upload a PDF, a .txt or .md file, or photos (JPG, PNG, WEBP).")
