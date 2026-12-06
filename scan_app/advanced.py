from __future__ import annotations

import tempfile
from pathlib import Path

from .models import ScanPage
from .runtime import configure_paddlex_cache


def run_paddle_document_parser(pages: list[ScanPage], output_dir: str | Path) -> Path:
    """Parse document structure locally with PaddleOCR-VL's Python API."""
    if not pages:
        raise ValueError("Нет страниц для анализа.")

    configure_paddlex_cache()
    try:
        import numpy as np
        from paddleocr import PaddleOCRVL
    except ImportError as exc:
        raise RuntimeError(
            "Не удалось загрузить PaddleOCR-VL. Полная сборка включает библиотеку, "
            "но для первого запуска этого режима нужны его большие модели и доступ к интернету."
        ) from exc

    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    pipeline = PaddleOCRVL(pipeline_version="v1.8")
    structured_pages = []

    with tempfile.TemporaryDirectory(prefix="scan-studio-vl-") as temp_dir:
        temp_root = Path(temp_dir)
        for page_index, page in enumerate(pages, start=1):
            image_path = temp_root / f"page-{page_index:04d}.png"
            page.image.convert("RGB").save(image_path, format="PNG")
            result = list(pipeline.predict(input=str(image_path)))
            structured_pages.extend(result)
            for item in result:
                save_method = getattr(item, "save_to_markdown", None)
                if callable(save_method):
                    save_method(save_path=str(output_dir))

    if len(pages) > 1 and structured_pages:
        restructure = getattr(pipeline, "restructure_pages", None)
        if callable(restructure):
            for item in restructure(structured_pages):
                save_method = getattr(item, "save_to_markdown", None)
                if callable(save_method):
                    save_method(save_path=str(output_dir))

    return output_dir
