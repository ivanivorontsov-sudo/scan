from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from .scanner import (
    ScannerDevice,
    ScannerSettings,
    list_scanners,
    show_scanner_driver_properties,
)


class ScannerSettingsDialog(QDialog):
    """Device selection and basic acquisition settings."""

    def __init__(self, current: ScannerSettings | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки сканера")
        self.setMinimumWidth(470)
        self.settings = current or ScannerSettings()
        self.devices: list[ScannerDevice] = []

        root = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(12)

        device_row = QHBoxLayout()
        self.device_combo = QComboBox()
        self.refresh_button = QPushButton("Обновить")
        self.refresh_button.clicked.connect(self.refresh_devices)
        device_row.addWidget(self.device_combo, 1)
        device_row.addWidget(self.refresh_button)
        form.addRow("Устройство:", device_row)

        self.resolution_combo = QComboBox()
        for dpi in (75, 100, 150, 200, 300, 400, 600, 1200):
            self.resolution_combo.addItem(f"{dpi} dpi", dpi)
        selected_resolution = self.resolution_combo.findData(self.settings.resolution)
        self.resolution_combo.setCurrentIndex(max(0, selected_resolution))
        form.addRow("Разрешение:", self.resolution_combo)

        self.color_combo = QComboBox()
        self.color_combo.addItem("Цветное", "color")
        self.color_combo.addItem("Оттенки серого", "gray")
        self.color_combo.addItem("Чёрно-белое", "bw")
        color_index = self.color_combo.findData(self.settings.color_mode)
        self.color_combo.setCurrentIndex(max(0, color_index))
        form.addRow("Режим цвета:", self.color_combo)

        self.source_combo = QComboBox()
        self.source_combo.addItem("Автоматически", "auto")
        self.source_combo.addItem("Планшет", "flatbed")
        self.source_combo.addItem("Автоподатчик (ADF)", "feeder")
        source_index = self.source_combo.findData(self.settings.source)
        self.source_combo.setCurrentIndex(max(0, source_index))
        form.addRow("Источник бумаги:", self.source_combo)

        root.addLayout(form)

        note = QLabel(
            "PDF будет содержать само изображение каждой страницы. "
            "Для многостраничного документа после каждого скана можно добавить следующую страницу."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #65758a;")
        root.addWidget(note)

        driver_row = QHBoxLayout()
        driver_row.addStretch()
        self.driver_button = QPushButton("Параметры драйвера…")
        self.driver_button.clicked.connect(self.open_driver_settings)
        self.driver_button.setEnabled(os.name == "nt")
        driver_row.addWidget(self.driver_button)
        root.addLayout(driver_row)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color: #65758a;")
        root.addWidget(self.status_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.refresh_devices()

    def refresh_devices(self):
        previous_id = self.settings.device_id
        self.devices = list_scanners()
        self.device_combo.clear()
        self.device_combo.addItem("Автовыбор / системный диалог", "")
        for device in self.devices:
            self.device_combo.addItem(device.name, device.device_id)

        index = self.device_combo.findData(previous_id)
        self.device_combo.setCurrentIndex(index if index >= 0 else 0)
        if self.devices:
            self.status_label.setText(f"Найдено сканеров: {len(self.devices)}")
        else:
            if os.name == "nt":
                self.status_label.setText(
                    "WIA-сканеры не обнаружены. Проверьте подключение и драйвер. "
                    "Можно попробовать системный выбор устройства."
                )
            else:
                self.status_label.setText(
                    "SANE-сканеры не обнаружены или не установлен scanimage."
                )

    def open_driver_settings(self):
        device_id = str(self.device_combo.currentData() or "")
        if not device_id:
            QMessageBox.information(
                self, "Параметры драйвера",
                "Сначала выберите конкретный сканер из списка."
            )
            return
        try:
            show_scanner_driver_properties(device_id)
        except Exception as exc:
            QMessageBox.warning(self, "Параметры драйвера", str(exc))

    def accept(self):
        device_id = str(self.device_combo.currentData() or "")
        device_name = self.device_combo.currentText()
        self.settings = ScannerSettings(
            device_id=device_id,
            device_name=device_name,
            resolution=int(self.resolution_combo.currentData()),
            color_mode=str(self.color_combo.currentData()),
            source=str(self.source_combo.currentData()),
        )
        super().accept()
