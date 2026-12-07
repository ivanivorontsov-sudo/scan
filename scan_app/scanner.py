from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def _save_wia_image(image, target: Path) -> Path:
    """Save a WIA image to a path that does not already exist.

    WIA ImageFile.SaveFile raises an 'file already exists' COM error if the
    destination exists, even when it is an empty placeholder from mkstemp().
    """
    target.unlink(missing_ok=True)
    try:
        image.SaveFile(str(target))
    except Exception:
        target.unlink(missing_ok=True)
        raise

    if not target.is_file() or target.stat().st_size == 0:
        target.unlink(missing_ok=True)
        raise RuntimeError("WIA завершил сканирование, но не создал файл изображения.")
    return target


def capture_from_scanner(resolution: int = 300) -> Path:
    """Acquire one page using Windows WIA or the SANE scanimage utility."""
    output_dir = Path.home() / "ScanStudio" / "Scans"
    output_dir.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="scan_", suffix=".png", dir=output_dir)
    os.close(fd)
    target = Path(name)

    if os.name == "nt":
        try:
            import win32com.client
        except ImportError as exc:
            target.unlink(missing_ok=True)
            raise RuntimeError(
                "Для сканирования через Windows WIA установите pywin32: "
                "python -m pip install pywin32"
            ) from exc
        try:
            dialog = win32com.client.Dispatch("WIA.CommonDialog")
            image = dialog.ShowAcquireImage(
                1, 0, 0,
                "{B96B3CAF-0728-11D3-9D7B-0000F81EF32E}",
                False, True, True,
            )
            if image is None:
                raise RuntimeError("Сканирование отменено.")
            return _save_wia_image(image, target)
        except Exception:
            target.unlink(missing_ok=True)
            raise

    scanimage = shutil.which("scanimage")
    if not scanimage:
        target.unlink(missing_ok=True)
        raise RuntimeError(
            "Не найдена программа scanimage. В Linux установите пакет SANE "
            "(например, sane-utils), подключите сканер и проверьте команду scanimage -L."
        )

    command = [
        scanimage,
        "--format=png",
        f"--resolution={max(75, min(int(resolution), 1200))}",
        "--mode=Color",
    ]
    try:
        with target.open("wb") as destination:
            result = subprocess.run(
                command,
                stdout=destination,
                stderr=subprocess.PIPE,
                check=False,
                timeout=180,
            )
        if result.returncode != 0 or target.stat().st_size < 100:
            detail = result.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(detail or "Сканер не вернул изображение.")
        return target
    except Exception:
        target.unlink(missing_ok=True)
        raise
