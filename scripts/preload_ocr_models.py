"""Warm PaddleOCR models into a folder that CI includes in the installer."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np


def main() -> None:
    cache = Path(os.environ.get("PADDLE_PDX_CACHE_HOME", "vendor/paddlex_cache")).resolve()
    cache.mkdir(parents=True, exist_ok=True)
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(cache)

    from paddleocr import PaddleOCR

    sample = np.full((180, 480, 3), 255, dtype=np.uint8)
    for language in ("ru", "en"):
        print(f"Preloading PaddleOCR model: {language}", flush=True)
        engine = PaddleOCR(
            lang=language,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=True,
        )
        list(engine.predict(input=sample))
        del engine

    print(f"Models are ready in {cache}", flush=True)


if __name__ == "__main__":
    main()
