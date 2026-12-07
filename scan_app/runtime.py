from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

_DLL_HANDLES = []


def application_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def configure_bundled_tesseract() -> bool:
    """Prefer the Tesseract runtime shipped inside the Windows installer."""
    root = application_root()
    candidates = [
        root / "tesseract",
        Path(__file__).resolve().parent.parent / "vendor" / "tesseract",
    ]
    executable_name = "tesseract.exe" if os.name == "nt" else "tesseract"

    for folder in candidates:
        executable = folder / executable_name
        tessdata = folder / "tessdata"
        if not executable.is_file() or not tessdata.is_dir():
            continue

        import pytesseract

        pytesseract.pytesseract.tesseract_cmd = str(executable)
        os.environ["TESSDATA_PREFIX"] = str(folder)
        os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")
        if os.name == "nt" and hasattr(os, "add_dll_directory"):
            try:
                _DLL_HANDLES.append(os.add_dll_directory(str(folder)))
            except OSError:
                pass
        return True
    return False


def configure_paddlex_cache() -> Path:
    """Use bundled OCR weights, copying them to a writable per-user cache."""
    root = application_root()
    bundled = root / "paddlex_cache"
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    destination = base / "ScanStudio" / "PaddleX"
    destination.mkdir(parents=True, exist_ok=True)

    if bundled.is_dir():
        try:
            shutil.copytree(bundled, destination, dirs_exist_ok=True)
        except OSError:
            # A partial cache is still usable; PaddleX can fetch any missing file.
            pass

    os.environ["PADDLE_PDX_CACHE_HOME"] = str(destination)
    return destination


def configure_bundled_ghostscript() -> bool:
    """Expose the Ghostscript copy shipped with the installer to OCRmyPDF."""
    root = application_root() / "ghostscript"
    binary_dir = root / "bin"
    executable = binary_dir / "gswin64c.exe"
    if not executable.is_file():
        return False

    os.environ["PATH"] = str(binary_dir) + os.pathsep + os.environ.get("PATH", "")
    os.environ["GS_PROG"] = str(executable)

    resource_dirs = [
        root / "Resource",
        root / "lib",
    ]
    existing = [str(path) for path in resource_dirs if path.is_dir()]
    if existing:
        os.environ["GS_LIB"] = os.pathsep.join(existing)
    if os.name == "nt" and hasattr(os, "add_dll_directory"):
        try:
            _DLL_HANDLES.append(os.add_dll_directory(str(binary_dir)))
        except OSError:
            pass
    return True


def resource_path(relative_path: str) -> Path:
    """Locate a read-only resource in source mode or a PyInstaller bundle."""
    bundle_root = Path(getattr(sys, "_MEIPASS", application_root()))
    return bundle_root / relative_path
