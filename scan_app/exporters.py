from __future__ import annotations

import base64
import csv
import html
import json
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from PIL import Image

from .models import OCRWord, ScanPage, group_words_into_lines, page_text


FORMATS = [
    ("PDF (текстовый слой после OCR)", ".pdf"),
    ("PDF/A (архивный)", ".pdfa"),
    ("Word", ".docx"),
    ("Текст", ".txt"),
    ("Markdown", ".md"),
    ("HTML", ".html"),
    ("JSON с координатами", ".json"),
    ("Excel", ".xlsx"),
    ("CSV", ".csv"),
    ("RTF", ".rtf"),
    ("EPUB", ".epub"),
    ("Многостраничный TIFF", ".tiff"),
    ("PNG (страницы отдельно)", ".png"),
    ("JPEG (страницы отдельно)", ".jpg"),
    ("WebP (страницы отдельно)", ".webp"),
    ("Свиток изображений (один длинный PNG)", "scroll_png"),
]


def _font_path() -> str | None:
    candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        Path("/Library/Fonts/Arial.ttf"),
    ]
    return next((str(path) for path in candidates if path.is_file()), None)


def _register_pdf_font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    path = _font_path()
    if not path:
        return "Helvetica"
    try:
        if "ScanStudioUnicode" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("ScanStudioUnicode", path))
        return "ScanStudioUnicode"
    except Exception:
        return "Helvetica"


def _draw_invisible_word(canvas, word: OCRWord, page: ScanPage, page_width: float, page_height: float):
    from reportlab.pdfbase.pdfmetrics import stringWidth

    scale_x = page_width / max(1, page.width)
    scale_y = page_height / max(1, page.height)
    font_name = _register_pdf_font()
    font_size = max(4.0, min(28.0, word.height * scale_y * 0.82))
    x = max(0.0, word.x * scale_x)
    baseline = page_height - (word.y + word.height * 0.82) * scale_y

    text = canvas.beginText()
    text.setTextOrigin(x, max(0.0, baseline))
    text.setFont(font_name, font_size)
    text.setTextRenderMode(3)
    text.textOut(word.text)
    canvas.drawText(text)


def save_scanned_pdf(
    pages: list[ScanPage],
    output: str | Path,
    dpi: int = 300,
) -> Path:
    """Create a visible image-only PDF from one or more scanned pages.

    The page image is always painted as the page background. This is intended
    for the direct "Scan to PDF" workflow and does not depend on OCR having run.
    """
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    if not pages:
        raise ValueError("Нет отсканированных страниц для создания PDF.")

    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    safe_dpi = max(75, min(int(dpi), 1200))
    pdf = canvas.Canvas(str(output), pageCompression=1)
    pdf.setTitle("Scan Studio — отсканированный документ")
    pdf.setAuthor("Scan Studio")

    for page in pages:
        width = page.width * 72.0 / safe_dpi
        height = page.height * 72.0 / safe_dpi
        pdf.setPageSize((width, height))
        pdf.drawImage(
            ImageReader(page.image.convert("RGB")),
            0, 0,
            width=width,
            height=height,
            preserveAspectRatio=False,
            mask="auto",
        )
        pdf.showPage()

    pdf.save()
    if not output.is_file() or output.stat().st_size < 100:
        output.unlink(missing_ok=True)
        raise RuntimeError("Не удалось создать PDF со сканированными страницами.")
    return output


def save_searchable_pdf(pages: list[ScanPage], output: str | Path, include_ocr: bool = True):
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    document = canvas.Canvas(str(output), pageCompression=1)
    for page in pages:
        page_width = page.width * 72.0 / max(1, page.dpi_x)
        page_height = page.height * 72.0 / max(1, page.dpi_y)
        document.setPageSize((page_width, page_height))
        document.drawImage(
            ImageReader(page.image.convert("RGB")),
            0, 0, width=page_width, height=page_height,
            preserveAspectRatio=False, mask="auto",
        )
        if include_ocr:
            if page.edited_text is not None:
                font_name = _register_pdf_font()
                text_obj = document.beginText(24, page_height - 30)
                text_obj.setFont(font_name, 9)
                text_obj.setTextRenderMode(3)
                for line in page.edited_text.splitlines():
                    text_obj.textLine(line)
                document.drawText(text_obj)
            else:
                for word in page.words:
                    if word.text.strip():
                        _draw_invisible_word(document, word, page, page_width, page_height)
        document.showPage()
    document.save()


def save_pdfa(pages: list[ScanPage], output: str | Path, languages: str = "rus+eng"):
    """Create a genuine PDF/A using the OCRmyPDF Python API."""
    from .runtime import configure_bundled_ghostscript, configure_bundled_tesseract

    configure_bundled_tesseract()
    configure_bundled_ghostscript()
    try:
        import ocrmypdf
    except ImportError as exc:
        raise RuntimeError(
            "Экспорт PDF/A требует OCRmyPDF. Установите: pip install 'scan-studio[pdfa]'."
        ) from exc

    with tempfile.TemporaryDirectory(prefix="scan-studio-pdfa-") as temp_dir:
        source = Path(temp_dir) / "source.pdf"
        save_searchable_pdf(pages, source, include_ocr=False)
        output_path = Path(output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            ocrmypdf.ocr(
                source,
                output_path,
                output_type="pdfa",
                deskew=True,
                rotate_pages=True,
                language=[item.strip() for item in languages.split("+") if item.strip()],
                jobs=2,
                use_threads=True,
                progress_bar=False,
            )
        except Exception as exc:
            output_path.unlink(missing_ok=True)
            raise RuntimeError(f"OCRmyPDF не смог создать PDF/A: {exc}") from exc


def save_docx(pages: list[ScanPage], output: str | Path):
    from docx import Document
    from docx.shared import Inches

    doc = Document()
    doc.core_properties.title = "Scan Studio — распознанный документ"
    doc.core_properties.author = "Scan Studio"
    for index, page in enumerate(pages):
        if index:
            doc.add_page_break()
        title = doc.add_paragraph()
        title.add_run(f"Страница {index + 1}").bold = True
        buffer = BytesIO()
        page.image.convert("RGB").save(buffer, format="JPEG", quality=82)
        buffer.seek(0)
        width_inches = min(6.2, max(2.0, page.width / 120.0))
        doc.add_picture(buffer, width=Inches(width_inches))
        for line in page_text(page).splitlines():
            if line.strip():
                doc.add_paragraph(line)
    doc.save(str(output))


def save_text(pages: list[ScanPage], output: str | Path, markdown: bool = False):
    if markdown:
        chunks = []
        for index, page in enumerate(pages, start=1):
            chunks.extend([f"## Страница {index}", "", page_text(page), ""])
        content = "\n".join(chunks)
    else:
        content = "\n\n".join(
            f"--- Страница {index} ---\n{page_text(page)}"
            for index, page in enumerate(pages, start=1)
        )
    Path(output).write_text(content, encoding="utf-8")


def save_html(pages: list[ScanPage], output: str | Path):
    chunks = [
        "<!doctype html><html lang=\"ru\"><head><meta charset=\"utf-8\">",
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">",
        "<title>Scan Studio — документ</title>",
        "<style>body{font:16px/1.55 system-ui,sans-serif;max-width:920px;margin:40px auto;padding:0 20px;color:#172033}"
        ".page{border-bottom:1px solid #ddd;padding:24px 0 40px}img{max-width:100%;height:auto}"
        ".text{white-space:pre-wrap}</style></head><body><h1>Распознанный документ</h1>",
    ]
    for index, page in enumerate(pages, start=1):
        data = BytesIO()
        page.image.convert("RGB").save(data, format="JPEG", quality=82)
        encoded = base64.b64encode(data.getvalue()).decode("ascii")
        chunks.append(
            f'<section class="page"><h2>Страница {index}</h2>'
            f'<img alt="Скан страницы {index}" src="data:image/jpeg;base64,{encoded}">'
            f'<div class="text">{html.escape(page_text(page))}</div></section>'
        )
    chunks.append("</body></html>")
    Path(output).write_text("\n".join(chunks), encoding="utf-8")


def _all_words(pages: list[ScanPage]):
    for page_number, page in enumerate(pages, start=1):
        for word in page.words:
            yield page_number, word


def save_json(pages: list[ScanPage], output: str | Path):
    payload = {
        "application": "Scan Studio",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "pages": [
            {
                "page": index,
                "source": page.source,
                "width": page.width,
                "height": page.height,
                "text": page_text(page),
                "words": [word.as_dict() for word in page.words],
            }
            for index, page in enumerate(pages, start=1)
        ],
    }
    Path(output).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _export_rows(pages: list[ScanPage]):
    for page_number, page in enumerate(pages, start=1):
        if page.words:
            for word in page.words:
                yield (
                    page_number, word.text, round(word.confidence, 4),
                    word.x, word.y, word.width, word.height,
                )
        else:
            text = page_text(page)
            if text.strip():
                yield (page_number, text, None, None, None, None, None)


def save_spreadsheet(pages: list[ScanPage], output: str | Path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "OCR"
    sheet.append(["Страница", "Текст", "Уверенность", "X", "Y", "Ширина", "Высота"])
    for row in _export_rows(pages):
        sheet.append(list(row))
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="19324D")
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    widths = [12, 60, 16, 12, 12, 14, 14]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    workbook.save(str(output))


def save_csv(pages: list[ScanPage], output: str | Path):
    with Path(output).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(["Страница", "Текст", "Уверенность", "X", "Y", "Ширина", "Высота"])
        for row in _export_rows(pages):
            writer.writerow(list(row))


def _rtf_escape(text: str) -> str:
    result = []
    for char in text:
        code = ord(char)
        if char in "\\{}":
            result.append("\\" + char)
        elif char == "\n":
            result.append(r"\line ")
        elif code < 128:
            result.append(char)
        else:
            signed = code if code < 32768 else code - 65536
            result.append(f"\\u{signed}?")
    return "".join(result)


def save_rtf(pages: list[ScanPage], output: str | Path):
    body = []
    for index, page in enumerate(pages, start=1):
        if index > 1:
            body.append(r"\page")
        body.append(r"\b " + _rtf_escape(f"Страница {index}") + r"\b0\par")
        body.append(_rtf_escape(page_text(page)).replace("\n", r"\par "))
    content = r"{\rtf1\ansi\deff0{\fonttbl{\f0 Arial;}}\f0\fs22 " + " ".join(body) + "}"
    Path(output).write_text(content, encoding="ascii", errors="strict")


def save_epub(pages: list[ScanPage], output: str | Path):
    output = Path(output)
    book_id = f"scanstudio-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
            '</rootfiles></container>',
        )
        manifest = []
        spine = []
        nav_items = []
        for index, page in enumerate(pages, start=1):
            image_name = f"page-{index:04d}.jpg"
            html_name = f"page-{index:04d}.xhtml"
            image_buffer = BytesIO()
            page.image.convert("RGB").save(image_buffer, format="JPEG", quality=84)
            archive.writestr(f"OEBPS/{image_name}", image_buffer.getvalue())
            body = xml_escape(page_text(page)).replace("\n", "<br/>")
            xhtml = (
                '<?xml version="1.0" encoding="utf-8"?>'
                '<html xmlns="http://www.w3.org/1999/xhtml" lang="ru"><head>'
                f'<title>Страница {index}</title></head><body><h1>Страница {index}</h1>'
                f'<img src="{image_name}" alt="Скан страницы {index}" style="max-width:100%"/>'
                f'<p>{body}</p></body></html>'
            )
            archive.writestr(f"OEBPS/{html_name}", xhtml)
            manifest.extend([
                f'<item id="p{index}" href="{html_name}" media-type="application/xhtml+xml"/>',
                f'<item id="i{index}" href="{image_name}" media-type="image/jpeg"/>',
            ])
            spine.append(f'<itemref idref="p{index}"/>')
            nav_items.append(f'<li><a href="{html_name}">Страница {index}</a></li>')
        nav = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
            '<head><title>Содержание</title></head><body><nav epub:type="toc"><h1>Содержание</h1><ol>'
            + "".join(nav_items) + "</ol></nav></body></html>"
        )
        archive.writestr("OEBPS/nav.xhtml", nav)
        archive.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0" encoding="utf-8"?>'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">'
            f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="bookid">{book_id}</dc:identifier>'
            '<dc:title>Scan Studio — распознанный документ</dc:title><dc:language>ru</dc:language>'
            '</metadata><manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            + "".join(manifest) + "</manifest><spine>" + "".join(spine) + "</spine></package>",
        )


def save_tiff(pages: list[ScanPage], output: str | Path):
    images = [page.image.convert("RGB") for page in pages]
    if not images:
        raise ValueError("Нет страниц для экспорта.")
    images[0].save(
        output, format="TIFF", save_all=True,
        append_images=images[1:], compression="tiff_lzw", dpi=(300, 300),
    )



def save_image_scroll(pages: list[ScanPage], output: str | Path) -> Path:
    """Join all page images into one tall, lossless PNG in document order."""
    if not pages:
        raise ValueError("Нет страниц для создания свитка изображений.")

    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)

    width = max(page.width for page in pages)
    separator = 12 if len(pages) > 1 else 0
    height = sum(page.height for page in pages) + separator * (len(pages) - 1)
    # Avoid exhausting memory on unusually large jobs. A multi-page TIFF is
    # better suited to very large collections of full-resolution scans.
    if width * height > 160_000_000:
        raise ValueError(
            "Свиток получился слишком большим для безопасного создания в памяти. "
            "Сохраните страницы в многостраничный TIFF или уменьшите число страниц."
        )

    scroll = Image.new("RGB", (width, height), "white")
    y = 0
    try:
        for index, page in enumerate(pages):
            image = page.image.convert("RGB")
            x = (width - image.width) // 2
            scroll.paste(image, (x, y))
            y += image.height
            if index < len(pages) - 1:
                # A subtle divider makes page boundaries visible in the scroll.
                scroll.paste((224, 230, 237), (0, y + separator // 2, width, y + separator // 2 + 1))
                y += separator

        dpi_x = max(1, int(getattr(pages[0], "dpi_x", 300) or 300))
        dpi_y = max(1, int(getattr(pages[0], "dpi_y", 300) or 300))
        scroll.save(output, format="PNG", dpi=(dpi_x, dpi_y), compress_level=3)
    except Exception:
        output.unlink(missing_ok=True)
        raise
    finally:
        scroll.close()

    if not output.is_file() or output.stat().st_size < 50:
        output.unlink(missing_ok=True)
        raise RuntimeError("Не удалось создать свиток изображений.")
    return output


def save_raster_pages(pages: list[ScanPage], output: str | Path, image_format: str):
    target = Path(output)
    folder = target.parent / f"{target.stem}_pages"
    folder.mkdir(parents=True, exist_ok=True)
    extension = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}[image_format]
    for index, page in enumerate(pages, start=1):
        destination = folder / f"{target.stem}_{index:04d}{extension}"
        image = page.image.convert("RGB")
        options = {"quality": 94} if image_format in {"JPEG", "WEBP"} else {}
        image.save(destination, format=image_format, **options)
    return folder


def export_document(
    pages: list[ScanPage],
    output: str | Path,
    languages: str = "rus+eng",
    format_override: str | None = None,
):
    if not pages:
        raise ValueError("Сначала добавьте или отсканируйте страницы.")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    suffix = (format_override or output.suffix).lower().lstrip(".")

    if suffix == "scroll_png":
        return save_image_scroll(pages, output)
    elif suffix == "pdf":
        save_searchable_pdf(pages, output, include_ocr=True)
    elif suffix == "pdfa":
        save_pdfa(pages, output, languages=languages)
    elif suffix == "docx":
        save_docx(pages, output)
    elif suffix == "txt":
        save_text(pages, output)
    elif suffix in {"md", "markdown"}:
        save_text(pages, output, markdown=True)
    elif suffix in {"html", "htm"}:
        save_html(pages, output)
    elif suffix == "json":
        save_json(pages, output)
    elif suffix == "xlsx":
        save_spreadsheet(pages, output)
    elif suffix == "csv":
        save_csv(pages, output)
    elif suffix == "rtf":
        save_rtf(pages, output)
    elif suffix == "epub":
        save_epub(pages, output)
    elif suffix in {"tif", "tiff"}:
        save_tiff(pages, output)
    elif suffix == "png":
        return save_raster_pages(pages, output, "PNG")
    elif suffix in {"jpg", "jpeg"}:
        return save_raster_pages(pages, output, "JPEG")
    elif suffix == "webp":
        return save_raster_pages(pages, output, "WEBP")
    else:
        raise ValueError(f"Неизвестный формат экспорта: {suffix}")
    return output
