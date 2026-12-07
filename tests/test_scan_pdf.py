from PIL import Image
import pypdfium2 as pdfium

from scan_app.exporters import save_scanned_pdf
from scan_app.models import ScanPage


def test_scanned_pdf_contains_visible_pages(tmp_path):
    first_image = Image.new("RGB", (120, 160), (240, 20, 30))
    second_image = Image.new("RGB", (120, 160), (20, 190, 70))
    pages = [
        ScanPage(first_image, source="front"),
        ScanPage(second_image, source="back"),
    ]
    output = tmp_path / "scan.pdf"

    result = save_scanned_pdf(pages, output, dpi=300)

    assert result.is_file()
    assert result.read_bytes().startswith(b"%PDF")
    document = pdfium.PdfDocument(str(result))
    try:
        assert len(document) == 2
        first_render = document[0].render(scale=1).to_pil().convert("RGB")
        second_render = document[1].render(scale=1).to_pil().convert("RGB")
        assert first_render.getpixel((first_render.width // 2, first_render.height // 2))[0] > 180
        assert second_render.getpixel((second_render.width // 2, second_render.height // 2))[1] > 120
    finally:
        document.close()
