from __future__ import annotations

import os

import pytest
from PIL import Image, ImageDraw

from scan_app.autocrop import autocrop_page, detect_content_box, page_state, restore_page_state
from scan_app.document import load_pages
from scan_app.models import OCRWord, ScanPage

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def scanned_sheet(border: int = 120, background=(25, 25, 25), size=(1000, 1400)) -> Image.Image:
    image = Image.new("RGB", size, background)
    draw = ImageDraw.Draw(image)
    width, height = size
    draw.rectangle([border, border, width - border - 30, height - border], fill=(250, 250, 247))
    for line in range(12):
        y = border + 160 + line * 45
        draw.rectangle([border + 110, y, width - border - 160, y + 14], fill=(20, 20, 20))
    stamp = [border + 30, height - border - 150, border + 150, height - border - 30]
    draw.ellipse(stamp, outline=(30, 60, 200), width=4)
    return image


def assert_contains(box, region):
    left, top, right, bottom = box
    assert left <= region[0] and top <= region[1] and right >= region[2] and bottom >= region[3]


def test_detects_scanner_border_and_keeps_content():
    image = scanned_sheet()
    detection = detect_content_box(image)
    assert detection.found
    left, top, right, bottom = detection.box
    assert left > 120 and top > 120
    assert right < 1000 - 150 - 30 + 40 and bottom < 1400 - 120
    assert_contains(detection.box, (120 + 30, 120 + 160, 1000 - 120 - 160, 1400 - 120 - 30))


def test_white_margins_are_trimmed():
    detection = detect_content_box(scanned_sheet(background=(255, 255, 255)))
    assert detection.found
    assert detection.box[0] > 120 and detection.box[1] > 200


def test_content_touching_edge_is_not_cut():
    image = Image.new("RGB", (800, 1000), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle([200, 200, 600, 700], fill="black")
    draw.rectangle([0, 450, 60, 520], fill=(200, 30, 30))
    detection = detect_content_box(image)
    assert detection.found
    assert detection.box[0] == 0
    assert_contains(detection.box, (0, 200, 600, 700))


def test_blank_and_noisy_pages_are_left_alone():
    assert not detect_content_box(Image.new("RGB", (700, 900), "white")).found
    noise = Image.effect_noise((600, 800), 120).convert("RGB")
    assert not detect_content_box(noise).found


def test_tiny_content_is_reported_as_unreliable():
    image = Image.new("RGB", (1000, 1000), "white")
    ImageDraw.Draw(image).rectangle([500, 500, 520, 520], fill="black")
    detection = detect_content_box(image)
    assert not detection.found
    assert detection.reason


def crop_and_undo(page: ScanPage):
    original_image = page.image
    original_bytes = original_image.tobytes()
    before = page_state(page)
    detection = autocrop_page(page)
    assert detection.found
    assert page.image.size != original_image.size
    restore_page_state(page, before)
    assert page.image is original_image
    assert page.image.tobytes() == original_bytes


def test_image_file_crop_and_undo(tmp_path):
    path = tmp_path / "scan.png"
    scanned_sheet().save(path, dpi=(300, 300))
    pages = load_pages([path])
    pages[0].words = [OCRWord("слово", 0.9, 300, 300, 80, 20), OCRWord("край", 0.5, 2, 2, 10, 10)]
    before_words = list(pages[0].words)
    box = detect_content_box(pages[0].image).box
    crop_and_undo(pages[0])
    assert pages[0].words == before_words
    autocrop_page(pages[0])
    assert pages[0].words[0].x == 300 - box[0]
    assert len(pages[0].words) == 1


def test_pdf_crop_and_undo(tmp_path):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    path = tmp_path / "scan.pdf"
    width, height = A4
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setFillColorRGB(0.2, 0.2, 0.2)
    pdf.rect(0, 0, width, height, fill=1, stroke=0)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.rect(40, 40, width - 80, height - 80, fill=1, stroke=0)
    pdf.setFillColorRGB(0, 0, 0)
    for line in range(20):
        pdf.drawString(110, height - 140 - line * 18, "Тестовая строка документа " * 2)
    pdf.save()
    pages = load_pages([path], pdf_dpi=100)
    assert len(pages) == 1
    crop_and_undo(pages[0])


def test_multipage_tiff_batch_crop_and_undo(tmp_path):
    path = tmp_path / "multi.tiff"
    frames = [scanned_sheet(), Image.new("RGB", (1000, 1400), "white"), scanned_sheet(border=60)]
    frames[0].save(path, save_all=True, append_images=frames[1:], compression="tiff_lzw")
    pages = load_pages([path])
    assert len(pages) == 3
    originals = [(page.image, page.image.tobytes()) for page in pages]
    states = [page_state(page) for page in pages]
    results = [autocrop_page(page) for page in pages]
    assert [result.found for result in results] == [True, False, True]
    assert pages[1].image is originals[1][0]
    for page, state in zip(pages, states):
        restore_page_state(page, state)
    for page, (image, data) in zip(pages, originals):
        assert page.image is image
        assert page.image.tobytes() == data


def test_window_batch_crop_undo_redo(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QMessageBox

    from scan_app.ui import MainWindow

    app = QApplication.instance() or QApplication([])
    messages = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args, **kwargs: messages.append(args[2])
    )
    window = MainWindow()
    pages = [
        ScanPage(image=scanned_sheet(), source="a"),
        ScanPage(image=Image.new("RGB", (800, 1000), "white"), source="b"),
        ScanPage(image=scanned_sheet(border=60), source="c"),
    ]
    originals = [page.image for page in pages]
    window.pages.extend(pages)
    window.current_index = 0
    window._refresh_list(save_editor=False)
    window.autocrop_all_pages()
    assert "2 из 3" in messages[-1]
    assert pages[0].image is not originals[0] and pages[2].image is not originals[2]
    assert pages[1].image is originals[1]
    window.undo_action.trigger()
    assert all(page.image is image for page, image in zip(pages, originals))
    window.redo_action.trigger()
    assert pages[0].image.size != originals[0].size
    window.undo_stack.undo()
    window.autocrop_current_page()
    cropped = pages[0].image
    assert cropped is not originals[0]
    window.restore_current_edges()
    assert pages[0].image is originals[0]
    window.undo_stack.undo()
    assert pages[0].image is cropped
    window.undo_stack.undo()
    assert pages[0].image is originals[0]
    window.page_list.setCurrentRow(1)
    window.autocrop_current_page()
    assert "без изменений" in messages[-1]
    window.close()
    app.processEvents()


def test_large_dark_content_is_not_mistaken_for_border():
    image = Image.new("RGB", (800, 1000), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle([200, 200, 600, 700], fill="black")
    detection = detect_content_box(image)
    assert detection.found
    assert_contains(detection.box, (200, 200, 600, 700))


def test_large_scanner_border_and_margins():
    image = Image.new("RGB", (1000, 1400), (20, 20, 20))
    draw = ImageDraw.Draw(image)
    draw.rectangle([300, 300, 700, 1100], fill="white")
    draw.rectangle([400, 500, 600, 800], fill="black")
    detection = detect_content_box(image)
    assert detection.found
    assert_contains(detection.box, (400, 500, 600, 800))
    assert detection.box[2] < 700 and detection.box[3] < 1100
    assert detection.box[0] > 300 and detection.box[1] > 300
