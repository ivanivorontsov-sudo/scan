from scan_app.models import OCRWord, ScanPage, document_text, group_words_into_lines


class FakeImage:
    width = 200
    height = 100


def test_words_are_grouped_into_lines():
    words = [
        OCRWord("мир", 0.99, 70, 10, 25, 12),
        OCRWord("Привет", 0.98, 10, 11, 50, 12),
        OCRWord("второй", 0.97, 10, 40, 45, 12),
    ]
    assert group_words_into_lines(words) == ["Привет мир", "второй"]


def test_document_text_uses_page_order():
    first = ScanPage(FakeImage(), words=[OCRWord("Первая", 0.9, 1, 1, 10, 10)])
    second = ScanPage(FakeImage(), edited_text="Вторая страница")
    result = document_text([first, second])
    assert "Первая" in result
    assert "Вторая страница" in result


def test_manual_text_overrides_ocr():
    page = ScanPage(FakeImage(), words=[OCRWord("ошибка", 0.8, 1, 1, 10, 10)])
    page.edited_text = "исправленный текст"
    assert document_text([page]).endswith("исправленный текст")
