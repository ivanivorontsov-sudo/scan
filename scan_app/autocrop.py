from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from .models import OCRWord, ScanPage

ANALYSIS_MAX_SIDE = 1600
STRIP_FRACTION = 0.01
MAX_STRIP_SPREAD = 38.0
MIN_DIFFERENCE = 28
BORDER_ROW_FRACTION = 0.004
PAPER_SHARE = 0.5
MIN_SPECK_AREA = 6
MIN_KEEP_FRACTION = 0.12
MIN_TRIM_FRACTION = 0.004
PADDING_FRACTION = 0.02
MIN_PADDING_PIXELS = 6
MAX_ROUNDS = 6
EDGE_SKIP_FRACTION = 0.004
UNRELIABLE = "Края не удалось определить надёжно: на странице почти не найдено содержимое."
NOTHING = "Лишних полей или рамки не найдено."


@dataclass(frozen=True)
class CropDetection:
    box: tuple[int, int, int, int] | None
    reason: str = ""

    @property
    def found(self) -> bool:
        return self.box is not None


@dataclass
class PageState:
    image: object
    words: list[OCRWord]


def page_state(page: ScanPage) -> PageState:
    return PageState(image=page.image, words=list(page.words))


def restore_page_state(page: ScanPage, state: PageState) -> None:
    page.image = state.image
    page.words = list(state.words)


def _analysis_array(image: Image.Image) -> tuple[np.ndarray, float]:
    rgb = image.convert("RGB")
    scale = min(1.0, ANALYSIS_MAX_SIDE / max(rgb.width, rgb.height))
    if scale < 1.0:
        size = (max(1, round(rgb.width * scale)), max(1, round(rgb.height * scale)))
        rgb = rgb.resize(size, Image.Resampling.BOX)
    return np.asarray(rgb, dtype=np.uint8), scale


def _paper_color(array: np.ndarray) -> np.ndarray:
    pixels = array.reshape(-1, 3)
    gray = cv2.cvtColor(array, cv2.COLOR_RGB2GRAY)
    level, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    bright = pixels[gray.reshape(-1) > level]
    if bright.size == 0:
        bright = pixels
    quantized = (bright // 16).astype(np.int32)
    codes = quantized[:, 0] * 256 + quantized[:, 1] * 16 + quantized[:, 2]
    dominant = int(np.bincount(codes).argmax())
    return np.median(bright[codes == dominant].astype(np.float32), axis=0)


def _difference_mask(array: np.ndarray, color: np.ndarray, threshold: float) -> np.ndarray:
    reference = np.empty_like(array)
    reference[:] = np.clip(np.round(color), 0, 255).astype(np.uint8)
    return (cv2.absdiff(array, reference).max(axis=2) > threshold).astype(np.uint8)


def _without_specks(mask: np.ndarray) -> np.ndarray:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if count <= 1:
        return mask
    keep = (stats[:, cv2.CC_STAT_AREA] >= MIN_SPECK_AREA).astype(np.uint8)
    keep[0] = 0
    return keep[labels]


def _region(array: np.ndarray, box: list[int]) -> np.ndarray:
    left, top, right, bottom = box
    return array[top:bottom, left:right]


def _profile(mask: np.ndarray, side: str) -> np.ndarray:
    counts = mask.sum(axis=0) if side in ("left", "right") else mask.sum(axis=1)
    return counts[::-1] if side in ("right", "bottom") else counts


def _line_length(region: np.ndarray, side: str) -> int:
    return region.shape[0] if side in ("left", "right") else region.shape[1]


def _depth(region: np.ndarray, side: str) -> int:
    size = region.shape[1] if side in ("left", "right") else region.shape[0]
    return max(2, round(size * STRIP_FRACTION))


def _strip(region: np.ndarray, side: str, depth: int) -> np.ndarray:
    if side == "left":
        return region[:, :depth]
    if side == "right":
        return region[:, region.shape[1] - depth:]
    if side == "top":
        return region[:depth]
    return region[region.shape[0] - depth:]


def _move(box: list[int], side: str, steps: int) -> None:
    if side == "left":
        box[0] += steps
    elif side == "right":
        box[2] -= steps
    elif side == "top":
        box[1] += steps
    else:
        box[3] -= steps


def _trim_border_side(array: np.ndarray, box: list[int], side: str, paper: np.ndarray) -> bool:
    region = _region(array, box)
    if region.shape[0] < 8 or region.shape[1] < 8:
        return False
    depth = _depth(region, side)
    pixels = _strip(region, side, depth).reshape(-1, 3).astype(np.float32)
    background = np.median(pixels, axis=0)
    spread = float(np.percentile(np.abs(pixels - background).max(axis=1), 90))
    if spread > MAX_STRIP_SPREAD:
        return False
    if float(np.abs(background - paper).max()) <= MIN_DIFFERENCE:
        return False
    threshold = max(MIN_DIFFERENCE, spread * 2.5)
    counts = _profile(_without_specks(_difference_mask(region, background, threshold)), side)
    line_length = _line_length(region, side)
    content = np.nonzero(counts > max(2, line_length * BORDER_ROW_FRACTION))[0]
    if content.size == 0 or int(content[0]) < 1:
        return False
    steps = int(content[0])
    skip = max(2, round(counts.size * EDGE_SKIP_FRACTION))
    paper_counts = _profile(1 - _difference_mask(region, paper, MIN_DIFFERENCE), side)
    following = paper_counts[steps + skip: steps + skip + depth]
    if following.size == depth and bool((following > line_length * PAPER_SHARE).all()):
        steps += skip
    _move(box, side, steps)
    return True


def _trim_paper_side(array: np.ndarray, box: list[int], side: str, paper: np.ndarray) -> bool:
    region = _region(array, box)
    if region.shape[0] < 8 or region.shape[1] < 8:
        return False
    counts = _profile(_without_specks(_difference_mask(region, paper, MIN_DIFFERENCE)), side)
    content = np.nonzero(counts > 0)[0]
    steps = int(content[0]) if content.size else counts.size
    if steps < 1:
        return False
    _move(box, side, steps)
    return True


def _too_small(box: list[int], width: int, height: int) -> bool:
    return (box[2] - box[0] < width * MIN_KEEP_FRACTION
            or box[3] - box[1] < height * MIN_KEEP_FRACTION)


def detect_content_box(image: Image.Image) -> CropDetection:
    array, scale = _analysis_array(image)
    height, width = array.shape[:2]
    if width < 16 or height < 16:
        return CropDetection(None, "Страница слишком маленькая для поиска краёв.")
    paper = _paper_color(array)
    box = [0, 0, width, height]
    for trim in (_trim_border_side, _trim_paper_side):
        for _ in range(MAX_ROUNDS):
            changed = False
            for side in ("top", "bottom", "left", "right"):
                changed = trim(array, box, side, paper) or changed
                if _too_small(box, width, height):
                    return CropDetection(None, UNRELIABLE)
            if not changed:
                break
    left, top, right, bottom = box
    if (
        left <= width * MIN_TRIM_FRACTION
        and top <= height * MIN_TRIM_FRACTION
        and width - right <= width * MIN_TRIM_FRACTION
        and height - bottom <= height * MIN_TRIM_FRACTION
    ):
        return CropDetection(None, NOTHING)
    full_width, full_height = image.width, image.height
    padding = max(MIN_PADDING_PIXELS, round(min(full_width, full_height) * PADDING_FRACTION))
    inverse = 1.0 / scale
    crop_left = max(0, int(np.floor(left * inverse)) - padding)
    crop_top = max(0, int(np.floor(top * inverse)) - padding)
    crop_right = min(full_width, int(np.ceil(right * inverse)) + padding)
    crop_bottom = min(full_height, int(np.ceil(bottom * inverse)) + padding)
    if (crop_left, crop_top, crop_right, crop_bottom) == (0, 0, full_width, full_height):
        return CropDetection(None, NOTHING)
    return CropDetection((crop_left, crop_top, crop_right, crop_bottom))


def _shift_words(words: list[OCRWord], box: tuple[int, int, int, int]) -> list[OCRWord]:
    left, top, right, bottom = box
    shifted = []
    for word in words:
        x0 = max(word.x, left)
        y0 = max(word.y, top)
        x1 = min(word.x + word.width, right)
        y1 = min(word.y + word.height, bottom)
        if x1 <= x0 or y1 <= y0:
            continue
        shifted.append(OCRWord(word.text, word.confidence, x0 - left, y0 - top, x1 - x0, y1 - y0))
    return shifted


def crop_page(page: ScanPage, box: tuple[int, int, int, int]) -> None:
    page.image = page.image.crop(box)
    page.words = _shift_words(page.words, box)


def autocrop_page(page: ScanPage) -> CropDetection:
    detection = detect_content_box(page.image)
    if detection.box is not None:
        crop_page(page, detection.box)
    return detection
