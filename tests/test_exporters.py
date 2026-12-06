import json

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
