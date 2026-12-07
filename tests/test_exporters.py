import json

from PIL import Image

from scan_app.exporters import export_document
from scan_app.models import OCRWord, ScanPage


class FakeImage:
    width = 200
    height = 100


def test_text_export(tmp_path):
    page = ScanPage(
        FakeImage(),
        words=[OCRWord("Проверка", 0.98, 10, 10, 70, 14)],
    )
    destination = tmp_path / "result.txt"
    export_document([page], destination, format_override=".txt")
    assert "Проверка" in destination.read_text(encoding="utf-8")


def test_json_export_preserves_word_boxes(tmp_path):
    page = ScanPage(
        FakeImage(),
        words=[OCRWord("Scan", 0.9, 11, 12, 30, 14)],
    )
    destination = tmp_path / "result.json"
    export_document([page], destination, format_override=".json")
    payload = json.loads(destination.read_text(encoding="utf-8"))
    assert payload["pages"][0]["words"][0]["bbox"]["x"] == 11
    assert payload["pages"][0]["text"] == "Scan"


def test_xlsx_and_csv_include_edited_pages(tmp_path):
    page = ScanPage(FakeImage(), edited_text="Отредактированный текст")
    xlsx = tmp_path / "result.xlsx"
    csv = tmp_path / "result.csv"
    export_document([page], xlsx)
    export_document([page], csv)
    assert xlsx.stat().st_size > 0
    assert "Отредактированный текст" in csv.read_text(encoding="utf-8-sig")



def test_scroll_png_export_stacks_pages_vertically(tmp_path):
    pages = [
        ScanPage(Image.new("RGB", (4, 3), (255, 0, 0)), dpi_x=200, dpi_y=200),
        ScanPage(Image.new("RGB", (2, 2), (0, 0, 255)), dpi_x=200, dpi_y=200),
    ]
    destination = tmp_path / "scroll.png"

    result = export_document(pages, destination, format_override="scroll_png")

    assert result == destination
    with Image.open(destination) as scroll:
        assert scroll.format == "PNG"
        assert scroll.size == (4, 3 + 12 + 2)
        assert scroll.getpixel((0, 0)) == (255, 0, 0)
        assert scroll.getpixel((1, 15)) == (0, 0, 255)


def test_png_export_saves_each_page_as_a_separate_file(tmp_path):
    pages = [
        ScanPage(Image.new("RGB", (3, 2), (10, 20, 30))),
        ScanPage(Image.new("RGB", (3, 2), (40, 50, 60))),
    ]
    destination = tmp_path / "scans.png"

    folder = export_document(pages, destination, format_override=".png")

    assert (folder / "scans_0001.png").is_file()
    assert (folder / "scans_0002.png").is_file()
