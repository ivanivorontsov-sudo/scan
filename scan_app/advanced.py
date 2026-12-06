from __future__ import annotations

from pathlib import Path

from .models import ScanPage
from .runtime import configure_paddlex_cache


def run_paddle_document_parser(pages: list[ScanPage], output_dir: str | Path) -> Path:
    """Parse document structure locally with PaddleOCR-VL's Python API."""
    if not pages:
        raise ValueError("Нет страниц для анализа.")

    configure_paddlex_cache()
    try:
        from paddleocr import PaddleOCRVL
    except ImportError as exc:
        raise RuntimeError(
            "Модуль разбора структуры входит в полную сборку Scan Studio. "
            "В исходной среде установите paddleocr[doc-parser] и PaddlePaddle."
        ) from exc

    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    pipeline = PaddleOCRVL(pipeline_version="v1.8")
    structured_pages = []
    for page_index, page in enumerate(pages, start=1):
        result = list(pipeline.predict(input=page.image.convert("RGB")))
        structured_pages.extend(result)
        for item_index, item in enumerate(result, start=1):
            save_method = getattr(item, "save_to_markdown", None)
            if callable(save_method):
                save_method(save_path=str(output_dir / f"page-{page_index:04d}-{item_index:02d}.md"))

    if len(pages) > 1 and structured_pages:
        restructure = getattr(pipeline, "restructure_pages", None)
        if callable(restructure):
            for index, item in enumerate(restructure(structured_pages), start=1):
                save_method = getattr(item, "save_to_markdown", None)
                if callable(save_method):
                    save_method(save_path=str(output_dir / f"document-{index:02d}.md"))

    return output_dir
