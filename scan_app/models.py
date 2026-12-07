from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable


@dataclass(slots=True)
class OCRWord:
    text: str
    confidence: float
    x: int
    y: int
    width: int
    height: int

    def as_dict(self) -> dict:
        return {
            "text": self.text,
            "confidence": round(float(self.confidence), 3),
            "bbox": {
                "x": int(self.x),
                "y": int(self.y),
                "width": int(self.width),
                "height": int(self.height),
            },
        }


@dataclass
class ScanPage:
    image: object
    source: str = ""
    words: list[OCRWord] = field(default_factory=list)
    edited_text: str | None = None
    rotation: int = 0
    dpi_x: int = 300
    dpi_y: int = 300

    @property
    def width(self) -> int:
        return int(self.image.width)

    @property
    def height(self) -> int:
        return int(self.image.height)


def group_words_into_lines(words: Iterable[OCRWord]) -> list[str]:
    """Rebuild readable lines from word boxes, tolerating small baseline drift."""
    ordered = sorted(words, key=lambda word: (word.y + word.height / 2, word.x))
    lines: list[list[OCRWord]] = []

    for word in ordered:
        if not word.text.strip():
            continue
        center = word.y + word.height / 2
        target = None
        for line in reversed(lines[-4:]):
            line_center = sum(w.y + w.height / 2 for w in line) / len(line)
            average_height = sum(max(1, w.height) for w in line) / len(line)
            if abs(center - line_center) <= max(8, average_height * 0.65):
                target = line
                break
        if target is None:
            lines.append([word])
        else:
            target.append(word)

    result = []
    for line in lines:
        line.sort(key=lambda word: word.x)
        result.append(" ".join(word.text.strip() for word in line if word.text.strip()))
    return result


def page_text(page: ScanPage) -> str:
    if page.edited_text is not None:
        return page.edited_text
    return "\n".join(group_words_into_lines(page.words))


def document_text(pages: Iterable[ScanPage]) -> str:
    return "\n\n".join(
        f"--- Страница {index} ---\n{page_text(page)}"
        for index, page in enumerate(pages, start=1)
    )
