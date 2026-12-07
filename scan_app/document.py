from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

from .models import ScanPage


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
PDF_EXTENSIONS = {".pdf"}


def load_pages(paths: list[str | Path], pdf_dpi: int = 300) -> list[ScanPage]:
    """Load images, multipage TIFFs and PDFs into RGB page objects."""
    pages: list[ScanPage] = []
    for raw_path in paths:
        path = Path(raw_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Файл не найден: {path}")
        suffix = path.suffix.lower()

        if suffix in PDF_EXTENSIONS:
            try:
                import pypdfium2 as pdfium
            except ImportError as exc:
                raise RuntimeError("Для чтения PDF установите пакет pypdfium2.") from exc

            pdf = pdfium.PdfDocument(str(path))
            try:
                scale = pdf_dpi / 72.0
                for page_index in range(len(pdf)):
                    bitmap = pdf[page_index].render(scale=scale)
                    image = bitmap.to_pil().convert("RGB")
                    pages.append(ScanPage(image=image, source=f"{path.name} · {page_index + 1}", dpi_x=pdf_dpi, dpi_y=pdf_dpi))
            finally:
                pdf.close()
            continue

        if suffix in IMAGE_EXTENSIONS:
            with Image.open(path) as source:
                frame_count = getattr(source, "n_frames", 1)
                for frame_index in range(frame_count):
                    source.seek(frame_index)
                    raw_dpi = source.info.get("dpi", (300, 300))
                    try:
                        dpi_x, dpi_y = (int(round(float(raw_dpi[0]))), int(round(float(raw_dpi[1]))))
                    except (TypeError, ValueError, IndexError):
                        dpi_x = dpi_y = 300
                    dpi_x = max(1, dpi_x)
                    dpi_y = max(1, dpi_y)
                    image = ImageOps.exif_transpose(source.copy()).convert("RGB")
                    label = path.name if frame_count == 1 else f"{path.name} · {frame_index + 1}"
                    pages.append(ScanPage(image=image, source=label, dpi_x=dpi_x, dpi_y=dpi_y))
            continue

        raise ValueError(f"Формат {suffix or 'без расширения'} не поддерживается: {path.name}")

    if not pages:
        raise ValueError("В выбранных файлах не найдено страниц.")
    return pages
