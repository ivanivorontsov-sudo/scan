from pathlib import Path

from scan_app.scanner import ScannerSettings, _save_wia_image, parse_sane_devices


def test_wia_save_removes_precreated_temp_file(tmp_path):
    destination = tmp_path / "scan_test.png"
    destination.write_bytes(b"empty tempfile placeholder")

    class FakeWiaImage:
        def SaveFile(self, path):
            target = Path(path)
            assert not target.exists()
            target.write_bytes(b"fake PNG data")

    result = _save_wia_image(FakeWiaImage(), destination)
    assert result == destination
    assert result.read_bytes() == b"fake PNG data"


def test_wia_save_cleans_up_after_com_error(tmp_path):
    destination = tmp_path / "scan_error.png"
    destination.write_bytes(b"empty tempfile placeholder")

    class FailingWiaImage:
        def SaveFile(self, path):
            raise RuntimeError("WIA file already exists")

    try:
        _save_wia_image(FailingWiaImage(), destination)
    except RuntimeError as error:
        assert "already exists" in str(error)
    else:
        raise AssertionError("WIA error should be propagated")

    assert not destination.exists()


def test_parse_sane_devices():
    quote = chr(96)
    output = (
        "device " + quote + "usb:001:004' is a HP flatbed scanner\n"
        + "device " + quote + "airscan:e0:Office MFP' is a network scanner\n"
    )
    devices = parse_sane_devices(output)
    assert [d.device_id for d in devices] == ["usb:001:004", "airscan:e0:Office MFP"]
    assert devices[0].name == "a HP flatbed scanner"
    assert devices[1].backend == "sane"


def test_default_scanner_settings_are_safe():
    settings = ScannerSettings()
    assert settings.resolution == 300
    assert settings.color_mode == "color"
    assert settings.source == "auto"
