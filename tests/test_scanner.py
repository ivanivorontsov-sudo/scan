from scan_app.scanner import _save_wia_image


class FakeWiaImage:
    def __init__(self, payload=b"fake PNG data"):
        self.payload = payload
        self.called = False

    def SaveFile(self, path):
        from pathlib import Path

        destination = Path(path)
        assert not destination.exists(), "WIA must receive a non-existing output path"
        destination.write_bytes(self.payload)
        self.called = True


def test_wia_save_removes_precreated_temp_file(tmp_path):
    destination = tmp_path / "scan_test.png"
    destination.write_bytes(b"empty tempfile placeholder")

    image = FakeWiaImage()
    result = _save_wia_image(image, destination)

    assert image.called
    assert result == destination
    assert result.read_bytes() == b"fake PNG data"


def test_wia_save_removes_partial_file_after_com_error(tmp_path):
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
