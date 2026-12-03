"""Read course rows without sending a transcript to a model or retaining the file."""

from functools import cache
from io import BytesIO
from pathlib import Path
import logging
import re
from shutil import which
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from pypdf import PdfReader
from pypdf.constants import UserAccessPermissions
from pypdf.errors import PdfReadError

from .schema import TranscriptCourse, TranscriptImport


MAX_TRANSCRIPT_BYTES = 12 * 1024 * 1024
MAX_PAGES = 20
IMAGE_OCR_SECONDS = 22
PDF_OCR_SECONDS = 35
logger = logging.getLogger(__name__)
CODE_PATTERN = re.compile(
    r"(?<![A-Z0-9])(?:(?P<dept>[A-Z]{2,5})[ \t.:-]+|(?P<compact>[A-Z]{4}))"
    r"(?P<before>[A-Z]{1,2})?[ \t]*(?P<number>\d{4})(?P<after>[A-Z]{1,2})?(?![A-Z0-9])"
)
NO_CREDIT = re.compile(r"\b(?:IN[ -]?PROGRESS|ENROLLED|PENDING|WITHDRAWN|NOT COMPLETED)\b", re.I)
TRAILING_GRADE = re.compile(
    r"(?<!\S)(?:\d+(?:\.\d+)?[ \t]+|\d+\.\d+)?(A[-+]?|B[-+]?|C[-+]?|D[-+]?|F|P|PASS|W|UW|IN|IP|R|S|U|NP)"
    r"(?:[ \t]+\d+(?:\.\d+)?){0,3}[ \t]*$", re.I
)
PASSES = {"A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "P", "PASS", "S"}
NON_COURSE = {
    "FALL", "SPRING", "SUMMER", "WINTER", "YEAR", "TERM", "PAGE", "DATE", "ISSUED", "ID", "CUNYID",
    "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUNE", "JUL", "JULY", "AUG", "SEP", "OCT", "NOV", "DEC",
}


class TranscriptError(ValueError):
    pass


class TranscriptTimeout(TranscriptError):
    pass


def parse_course_rows(text: str) -> list[TranscriptCourse]:
    courses: dict[str, TranscriptCourse] = {}
    for line in text.splitlines():
        matches = list(CODE_PATTERN.finditer(line.upper()))
        for index, match in enumerate(matches):
            department = match["dept"] or match["compact"]
            if department in NON_COURSE:
                continue
            prefix = match["before"] or match["after"] or ""
            code = f"{department} {prefix}{match['number']}"
            stop = matches[index + 1].start() if index + 1 < len(matches) else len(line)
            tail = line[match.end():stop].strip(" \t:-")
            grade = TRAILING_GRADE.search(tail)
            if NO_CREDIT.search(tail) or (grade and grade[1].upper() not in PASSES):
                status = "not_completed"
            elif grade and prefix:
                status = "completed"
            else:
                status = "review"
            title = tail[:grade.start()] if grade else tail
            title = re.split(r"\s{2,}|\bIN[ -]?PROGRESS\b", title, maxsplit=1, flags=re.I)[0].strip(" \t:-")
            row = TranscriptCourse(code=code, title=title[:160] or None, status=status)
            existing = courses.get(code)
            if existing is None or (status == "completed" and existing.status != "completed"):
                courses[code] = row
            if len(courses) >= 200:
                return list(courses.values())
    return list(courses.values())


@cache
def swift_module_cache() -> TemporaryDirectory:
    return TemporaryDirectory(prefix="planner-vision-modules-")


def remaining(deadline):
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise TranscriptTimeout("Reading the transcript timed out. Try a cropped image or a PDF with selectable text.")
    return seconds


def run_ocr_command(command, deadline):
    try:
        return subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=remaining(deadline), check=True).stdout
    except subprocess.TimeoutExpired:
        raise TranscriptTimeout(
            "Reading the transcript timed out. Try a cropped image or a PDF with selectable text."
        ) from None


def ocr(data: bytes, suffix: str) -> str:
    deadline = monotonic() + (PDF_OCR_SECONDS if suffix == "pdf" else IMAGE_OCR_SECONDS)
    swift = which("swift") if sys.platform == "darwin" else None
    tesseract = which("tesseract")
    if not swift and not tesseract:
        raise TranscriptError("The image reader is unavailable. Use a PDF with selectable text.")
    with TemporaryDirectory(prefix="planner-transcript-") as temporary:
        directory = Path(temporary)
        document = directory / f"document.{suffix}"
        document.write_bytes(data)
        if swift:
            try:
                script = Path(__file__).with_name("resources") / "transcript_ocr.swift"
                return run_ocr_command([swift, "-module-cache-path", swift_module_cache().name,
                                        str(script), str(document)], deadline)
            except (subprocess.CalledProcessError, OSError) as exc:
                logger.info("Apple Vision transcript reader failed (%s).", type(exc).__name__)
        if tesseract:
            try:
                images = [document]
                if suffix == "pdf":
                    renderer = which("pdftoppm")
                    if not renderer:
                        raise TranscriptError("Reading a scanned PDF requires Poppler on this server. Try a PNG or JPEG.")
                    run_ocr_command([renderer, "-l", str(MAX_PAGES), "-scale-to", "2400", "-png",
                                     str(document), str(directory / "page")], deadline)
                    images = sorted(directory.glob("page-*.png"))
                return "\n".join(run_ocr_command([tesseract, str(image), "stdout"], deadline)
                                 for image in images)
            except (subprocess.CalledProcessError, OSError) as exc:
                logger.info("Tesseract transcript reader failed (%s).", type(exc).__name__)
    raise TranscriptError("Could not read this scan. Try a clear PNG or JPEG, or a PDF with selectable text.")


def import_transcript(data: bytes, *, allow_ocr: bool = True) -> TranscriptImport:
    if data.startswith(b"%PDF-"):
        try:
            document = PdfReader(BytesIO(data))
            if document.is_encrypted:
                if not document.decrypt(""):
                    raise TranscriptError("This PDF requires an opening password. Upload an unlocked copy or a screenshot.")
                permissions = document.user_access_permissions
                if document.are_permissions_valid is False or permissions is None or not (
                    permissions & UserAccessPermissions.EXTRACT
                ):
                    raise TranscriptError("This PDF restricts text extraction. Upload a copy that allows extraction.")
            if len(document.pages) > MAX_PAGES:
                raise TranscriptError("Upload a transcript with 20 pages or fewer.")
            pages = [page.extract_text(extraction_mode="layout") or "" for page in document.pages]
        except (PdfReadError, ValueError, OSError, TypeError) as exc:
            if isinstance(exc, TranscriptError):
                raise
            raise TranscriptError("Could not read this PDF. Try saving a fresh copy.") from None
        text = "\n".join(pages)
        courses = parse_course_rows(text)
        if any(not page.strip() for page in pages) or not courses:
            if not allow_ocr:
                if not courses:
                    raise TranscriptError("Upload a PDF with selectable text. Scan recognition is available in the local planner.")
                return TranscriptImport(method="pdf_text", courses=courses,
                                        warning="Only pages with selectable text were read. Review the detected courses.")
            try:
                scanned = ocr(data, "pdf")
            except TranscriptError:
                if not courses:
                    raise
                return TranscriptImport(method="pdf_text", courses=courses,
                                        warning="Some pages could not be read. Review the detected courses.")
            return TranscriptImport(method="pdf_ocr", courses=parse_course_rows(text + "\n" + scanned))
        return TranscriptImport(method="pdf_text", courses=courses)
    if not allow_ocr:
        raise TranscriptError("Upload a PDF with selectable text. Image recognition is available in the local planner.")
    formats = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpg"), (b"II*\x00", "tif"),
               (b"MM\x00*", "tif"), (b"BM", "bmp"), (b"GIF87a", "gif"), (b"GIF89a", "gif"))
    suffix = next((kind for magic, kind in formats if data.startswith(magic)), None)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        suffix = "webp"
    if data[4:8] == b"ftyp" and data[8:12] in {b"heic", b"heix", b"mif1"}:
        suffix = "heic"
    if not suffix:
        raise TranscriptError("Upload a PDF or a supported image such as PNG, JPEG, TIFF, or HEIC.")
    return TranscriptImport(method="image_ocr", courses=parse_course_rows(ocr(data, suffix)))
