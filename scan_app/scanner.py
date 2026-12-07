from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


WIA_DEVICE_SCANNER = 1
WIA_FORMAT_PNG = "{B96B3CAF-0728-11D3-9D7B-0000F81EF32E}"
WIA_FORMAT_BMP = "{B96B3CAB-0728-11D3-9D7B-0000F81EF32E}"
WIA_DPS_DOCUMENT_HANDLING_SELECT = 3088
WIA_IPS_CUR_INTENT = 6146
WIA_IPS_XRES = 6147
WIA_IPS_YRES = 6148

COLOR_INTENTS = {"color": 1, "gray": 2, "bw": 4}


@dataclass(frozen=True, slots=True)
class ScannerDevice:
    device_id: str
    name: str
    backend: str


@dataclass(slots=True)
class ScannerSettings:
    device_id: str = ""
    device_name: str = "Автовыбор сканера"
    resolution: int = 300
    color_mode: str = "color"
    source: str = "auto"


def parse_sane_devices(output: str) -> list[ScannerDevice]:
    """Parse scanimage -L output without assuming a particular backend."""
    devices: list[ScannerDevice] = []
    pattern = re.compile(r"device\s+(.+?)\s+is\s+(.+)", re.IGNORECASE)
    for line in output.splitlines():
        match = pattern.search(line.strip())
        if match:
            device_id = match.group(1).strip().strip(chr(96)).strip("'").strip('"')
            devices.append(ScannerDevice(device_id, match.group(2).strip(), "sane"))
    return devices


def list_scanners() -> list[ScannerDevice]:
    """List connected WIA scanners on Windows or SANE devices on Linux."""
    if os.name == "nt":
        try:
            import win32com.client
        except ImportError:
            return []
        try:
            manager = win32com.client.Dispatch("WIA.DeviceManager")
        except Exception:
            return []
        try:
            infos = manager.DeviceInfos
            device_count = int(infos.Count)
        except Exception:
            return []
        devices: list[ScannerDevice] = []
        for index in range(1, device_count + 1):
            info = infos.Item(index)
            try:
                if int(info.Type) != WIA_DEVICE_SCANNER:
                    continue
                name = str(info.Properties("Name").Value)
                devices.append(ScannerDevice(str(info.DeviceID), name, "wia"))
            except Exception:
                continue
        return devices

    scanimage = shutil.which("scanimage")
    if not scanimage:
        return []
    try:
        result = subprocess.run(
            [scanimage, "-L"], capture_output=True, text=True, check=False, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_sane_devices(result.stdout + "\n" + result.stderr)


def _set_com_property(properties, property_id: int, value: int) -> bool:
    """Set a WIA COM property if the connected scanner exposes it."""
    try:
        for index in range(1, int(properties.Count) + 1):
            prop = properties.Item(index)
            if int(prop.PropertyID) == property_id:
                prop.Value = int(value)
                return True
    except Exception:
        return False
    return False


def _save_wia_image(image, target: Path) -> Path:
    """Save a WIA ImageFile to a path that does not already exist."""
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


def _find_wia_item(device, source: str):
    items = device.Items
    fallback = items.Item(1)
    wanted = "feeder" if source == "feeder" else "flatbed" if source == "flatbed" else ""
    if not wanted:
        return fallback
    for index in range(1, int(items.Count) + 1):
        item = items.Item(index)
        try:
            name = str(item.Properties("Name").Value).lower()
        except Exception:
            name = ""
        if wanted in name:
            return item
    return fallback


def _connect_wia_device(device_id: str):
    import win32com.client

    manager = win32com.client.Dispatch("WIA.DeviceManager")
    if device_id:
        for index in range(1, int(manager.DeviceInfos.Count) + 1):
            info = manager.DeviceInfos.Item(index)
            if str(info.DeviceID) == device_id:
                return info.Connect()
        raise RuntimeError(
            "Выбранный сканер больше не обнаружен. Откройте настройки и выберите устройство заново."
        )
    dialog = win32com.client.Dispatch("WIA.CommonDialog")
    device = dialog.ShowSelectDevice(WIA_DEVICE_SCANNER, True, True)
    if device is None:
        raise RuntimeError("Сканер не выбран.")
    return device


def show_scanner_driver_properties(device_id: str) -> None:
    """Open the manufacturer's WIA property dialog for a selected scanner."""
    if os.name != "nt":
        raise RuntimeError("Окно настроек драйвера доступно только в Windows.")
    import win32com.client

    device = _connect_wia_device(device_id)
    dialog = win32com.client.Dispatch("WIA.CommonDialog")
    dialog.ShowDeviceProperties(device)


def _capture_wia(settings: ScannerSettings, target: Path) -> Path:
    try:
        device = _connect_wia_device(settings.device_id)
        if settings.source in {"feeder", "flatbed"}:
            source_flag = 1 if settings.source == "feeder" else 2
            _set_com_property(device.Properties, WIA_DPS_DOCUMENT_HANDLING_SELECT, source_flag)

        item = _find_wia_item(device, settings.source)
        properties = item.Properties
        if settings.source in {"feeder", "flatbed"}:
            source_flag = 1 if settings.source == "feeder" else 2
            _set_com_property(properties, WIA_DPS_DOCUMENT_HANDLING_SELECT, source_flag)
        _set_com_property(
            properties, WIA_IPS_CUR_INTENT,
            COLOR_INTENTS.get(settings.color_mode, COLOR_INTENTS["color"]),
        )
        _set_com_property(properties, WIA_IPS_XRES, settings.resolution)
        _set_com_property(properties, WIA_IPS_YRES, settings.resolution)

        try:
            image = item.Transfer(WIA_FORMAT_PNG)
            return _save_wia_image(image, target)
        except Exception as png_error:
            target.unlink(missing_ok=True)
            bmp_target = target.with_suffix(".bmp")
            try:
                image = item.Transfer(WIA_FORMAT_BMP)
                return _save_wia_image(image, bmp_target)
            except Exception as bmp_error:
                target.unlink(missing_ok=True)
                bmp_target.unlink(missing_ok=True)
                raise RuntimeError(
                    "Сканер не смог передать изображение ни в PNG, ни в BMP. "
                    f"PNG: {png_error}; BMP: {bmp_error}"
                ) from bmp_error
    except Exception:
        target.unlink(missing_ok=True)
        raise


def _capture_sane(settings: ScannerSettings, target: Path) -> Path:
    scanimage = shutil.which("scanimage")
    if not scanimage:
        target.unlink(missing_ok=True)
        raise RuntimeError(
            "Не найдена программа scanimage. В Linux установите SANE "
            "(например, sane-utils) и проверьте подключение командой scanimage -L."
        )

    mode = {"color": "Color", "gray": "Gray", "bw": "Lineart"}.get(
        settings.color_mode, "Color"
    )
    command = [
        scanimage, "--format=png",
        f"--resolution={max(75, min(int(settings.resolution), 1200))}",
        f"--mode={mode}",
    ]
    if settings.device_id:
        command.extend(["--device-name", settings.device_id])
    if settings.source == "flatbed":
        command.append("--source=Flatbed")
    elif settings.source == "feeder":
        command.append("--source=ADF")

    try:
        with target.open("wb") as destination:
            result = subprocess.run(
                command, stdout=destination, stderr=subprocess.PIPE,
                check=False, timeout=300,
            )
        if result.returncode != 0 or target.stat().st_size < 100:
            detail = result.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(detail or "Сканер не вернул изображение.")
        return target
    except Exception:
        target.unlink(missing_ok=True)
        raise


def capture_from_scanner(settings: ScannerSettings | None = None) -> Path:
    """Acquire one page with the selected scanner and user-configured settings."""
    settings = settings or ScannerSettings()
    output_dir = Path.home() / "ScanStudio" / "Scans"
    output_dir.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="scan_", suffix=".png", dir=output_dir)
    os.close(fd)
    target = Path(name)
    if os.name == "nt":
        return _capture_wia(settings, target)
    return _capture_sane(settings, target)
