from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .models import ScanPage


def run_paddle_document_parser(pages: list[ScanPage], output_dir: str | Path) -> Path:
    """Run the PaddleOCR-VL document parser on the current page batch."""
    executable = shutil.which("paddleocr")
    if not executable:
        raise RuntimeError(
            "Не найдена команда paddleocr. Установите PaddleOCR 3.8+: "
            "pip install 'scan-studio[paddle]'. При первом запуске будут загружены модели."
        )

    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="scan-studio-vl-") as temp_dir:
        input_pdf = Path(temp_dir) / "input.pdf"
        doc = canvas.Canvas(str(input_pdf))
        for page in pages:
            width = page.width * 72 / 240
            height = page.height * 72 / 240
            doc.setPageSize((width, height))
            doc.drawImage(
                ImageReader(page.image.convert("RGB")), 0, 0,
                width=width, height=height, preserveAspectRatio=False,
            )
            doc.showPage()
        doc.save()

        command = [
            executable, "doc_parser", "-i", str(input_pdf),
            "--pipeline_version", "v1.8", "--save_path", str(output_dir),
        ]
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=7200,
            cwd=str(output_dir),
        )
        if result.returncode != 0:
            raise RuntimeError(
                "PaddleOCR-VL не завершил разбор документа.\n"
                + (result.stderr or result.stdout or "Неизвестная ошибка")
            )
    return output_dir
