from __future__ import annotations

from functools import lru_cache
import json

import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageEnhance, ImageOps

from .models import OCRWord
from .runtime import configure_bundled_tesseract, configure_paddlex_cache


def prepare_image(image: Image.Image, enhance: bool = True, deskew: bool = True) -> Image.Image:
    """Improve contrast and optionally deskew a page before recognition."""
    rgb = ImageOps.exif_transpose(image).convert("RGB")
    if not enhance and not deskew:
        return rgb

    array = cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2GRAY)
    if enhance:
        array = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(array)
        array = cv2.fastNlMeansDenoising(array, None, 7, 7, 21)

    if deskew:
        binary = cv2.threshold(array, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
        coordinates = cv2.findNonZero(binary)
        if coordinates is not None and len(coordinates) > 20:
            angle = cv2.minAreaRect(coordinates)[-1]
            angle = -(90 + angle) if angle < -45 else -angle
            if 0.15 < abs(angle) < 12:
                height, width = array.shape
                matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
                array = cv2.warpAffine(
                    array,
                    matrix,
                    (width, height),
                    flags=cv2.INTER_CUBIC,
                    borderMode=cv2.BORDER_CONSTANT,
                    borderValue=255,
                )

    return Image.fromarray(array).convert("RGB")


def _tesseract_words(image: Image.Image, languages: str, psm: int = 3) -> list[OCRWord]:
    configure_bundled_tesseract()
    try:
        pytesseract.get_tesseract_version()
    except Exception as exc:
        raise RuntimeError(
            "Не найден Tesseract OCR. Установите Tesseract и языковые данные rus/eng, "
            "затем перезапустите Scan Studio."
        ) from exc

    installed = set(pytesseract.get_languages(config=""))
    requested = [item.strip() for item in languages.split("+") if item.strip()]
    missing = [item for item in requested if item not in installed]
    if missing:
        raise RuntimeError(
            "В Tesseract отсутствуют языковые модели: "
            + ", ".join(missing)
            + ". Установите соответствующие traineddata и повторите распознавание."
        )

    data = pytesseract.image_to_data(
        image,
        lang="+".join(requested) if requested else "eng",
        config=f"--oem 3 --psm {int(psm)}",
        output_type=pytesseract.Output.DICT,
    )
    words: list[OCRWord] = []
    for index, raw_text in enumerate(data.get("text", [])):
        text = str(raw_text).strip()
        try:
            confidence = float(data["conf"][index])
        except (TypeError, ValueError, KeyError):
            confidence = -1.0
        if not text or confidence < 0:
            continue
        words.append(
            OCRWord(
                text=text,
                confidence=confidence / 100.0,
                x=int(data["left"][index]),
                y=int(data["top"][index]),
                width=int(data["width"][index]),
                height=int(data["height"][index]),
            )
        )
    return words


@lru_cache(maxsize=4)
def _paddle_engine(language: str):
    configure_paddlex_cache()
    try:
        from paddleocr import PaddleOCR
    except ImportError as exc:
        raise RuntimeError(
            "PaddleOCR не установлен. Выполните: pip install 'scan-studio[paddle]' "
            "или установите paddleocr отдельно."
        ) from exc

    language_map = {
        "rus": "ru", "eng": "en", "pol": "pl", "deu": "de",
        "fra": "fr", "spa": "es", "ita": "it", "por": "pt",
        "jpn": "japan", "chi_sim": "ch", "kor": "korean",
    }
    paddle_language = language_map.get(language.split("+")[0].strip(), "en")
    return PaddleOCR(
        lang=paddle_language,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=True,
    )


def _paddle_words(image: Image.Image, languages: str) -> list[OCRWord]:
    language = languages.split("+")[0].strip() or "eng"
    engine = _paddle_engine(language)
    rgb = np.asarray(image.convert("RGB"))
    try:
        results = engine.predict(input=rgb)
    except TypeError:
        # Compatibility path for PaddleOCR 2.x installations.
        legacy = engine.ocr(rgb, cls=True)
        words: list[OCRWord] = []
        for page in legacy or []:
            for entry in page or []:
                polygon, recognition = entry
                text, score = recognition
                xs = [int(point[0]) for point in polygon]
                ys = [int(point[1]) for point in polygon]
                words.append(
                    OCRWord(
                        str(text), float(score), min(xs), min(ys),
                        max(xs) - min(xs), max(ys) - min(ys)
                    )
                )
        return words

    words = []
    for result in results or []:
        payload = getattr(result, "json", result)
        if callable(payload):
            payload = payload()
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except json.JSONDecodeError:
                continue
        if isinstance(payload, dict) and "res" in payload:
            payload = payload["res"]
        if not isinstance(payload, dict):
            continue

        texts = payload.get("rec_texts", [])
        scores = payload.get("rec_scores", [])
        polygons = payload.get("dt_polys", payload.get("rec_polys", []))
        for index, text in enumerate(texts):
            if not str(text).strip() or index >= len(polygons):
                continue
            polygon = np.asarray(polygons[index]).reshape(-1, 2)
            xs = polygon[:, 0].astype(int)
            ys = polygon[:, 1].astype(int)
            score = float(scores[index]) if index < len(scores) else 0.0
            words.append(
                OCRWord(
                    str(text), score, int(xs.min()), int(ys.min()),
                    int(xs.max() - xs.min()), int(ys.max() - ys.min())
                )
            )
    return words


def recognize(
    image: Image.Image,
    engine: str = "tesseract",
    languages: str = "rus+eng",
    psm: int = 3,
    enhance: bool = True,
    deskew: bool = True,
) -> list[OCRWord]:
    prepared = prepare_image(image, enhance=enhance, deskew=deskew)
    if engine == "paddle":
        return _paddle_words(prepared, languages)
    return _tesseract_words(prepared, languages, psm=psm)
