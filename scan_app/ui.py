from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThread, Signal
from PySide6.QtGui import QAction, QIcon, QImage, QKeySequence, QPixmap, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .advanced import run_paddle_document_parser
from .autocrop import PageState, autocrop_page, page_state, restore_page_state
from .document import load_pages
from .engines import recognize
from .exporters import FORMATS, export_document, save_raster_pages, save_scanned_pdf
from .models import ScanPage, group_words_into_lines, page_text
from .runtime import resource_path
from .scanner import ScannerSettings, capture_from_scanner
from .scanner_dialog import ScannerSettingsDialog


class OCRWorker(QThread):
    progress = Signal(int, int)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, pages: list[ScanPage], engine: str, languages: str):
        super().__init__()
        self.pages = pages
        self.engine = engine
        self.languages = languages

    def run(self):
        try:
            results = []
            total = len(self.pages)
            for index, page in enumerate(self.pages):
                words = recognize(
                    page.image,
                    engine=self.engine,
                    languages=self.languages,
                    psm=3,
                    enhance=True,
                    deskew=True,
                )
                results.append((index, words))
                self.progress.emit(index + 1, total)
            self.completed.emit(results)
        except Exception as exc:
            self.failed.emit(str(exc))


class LayoutWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, pages: list[ScanPage], destination: str):
        super().__init__()
        self.pages = pages
        self.destination = destination

    def run(self):
        try:
            result = run_paddle_document_parser(self.pages, self.destination)
            self.completed.emit(str(result))
        except Exception as exc:
            self.failed.emit(str(exc))


class PageStateCommand(QUndoCommand):
    def __init__(self, window: MainWindow, title: str, changes: list[tuple[ScanPage, PageState, PageState]]):
        super().__init__(title)
        self.window = window
        self.changes = changes
        self._first_redo = True

    def _apply(self, use_after: bool):
        self.window._save_editor_to_page()
        for page, before, after in self.changes:
            restore_page_state(page, after if use_after else before)
        self.window._page_states_changed()

    def redo(self):
        if self._first_redo:
            self._first_redo = False
            return
        self._apply(True)

    def undo(self):
        self._apply(False)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Scan Studio — сканирование и распознавание")
        icon_path = resource_path("resources/scanstudio.svg")
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.scanner_settings = self._load_scanner_settings()
        self.resize(1280, 820)
        self.setMinimumSize(920, 620)
        self.pages: list[ScanPage] = []
        self.current_index = -1
        self.ocr_worker: OCRWorker | None = None
        self.layout_worker: LayoutWorker | None = None
        self._changing_editor = False
        self.undo_stack = QUndoStack(self)

        self._build_ui()
        self._build_menu()
        self._set_ready(False)

    def _load_scanner_settings(self) -> ScannerSettings:
        store = QSettings("IvanVorontsov", "Scan Studio")
        return ScannerSettings(
            device_id=str(store.value("scanner/device_id", "")),
            device_name=str(store.value("scanner/device_name", "Автовыбор сканера")),
            resolution=int(store.value("scanner/resolution", 300)),
            color_mode=str(store.value("scanner/color_mode", "color")),
            source=str(store.value("scanner/source", "auto")),
        )

    def _store_scanner_settings(self):
        store = QSettings("IvanVorontsov", "Scan Studio")
        store.setValue("scanner/device_id", self.scanner_settings.device_id)
        store.setValue("scanner/device_name", self.scanner_settings.device_name)
        store.setValue("scanner/resolution", self.scanner_settings.resolution)
        store.setValue("scanner/color_mode", self.scanner_settings.color_mode)
        store.setValue("scanner/source", self.scanner_settings.source)

    def open_scanner_settings(self):
        dialog = ScannerSettingsDialog(self.scanner_settings, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.scanner_settings = dialog.settings
            self._store_scanner_settings()
            self.status_label.setText(
                f"Сканер: {self.scanner_settings.device_name} · "
                f"{self.scanner_settings.resolution} dpi"
            )

    def _build_ui(self):
        toolbar = QToolBar("Основные действия")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        actions = [
            ("Добавить файлы", "Открыть изображения и PDF", self.open_files),
            ("Сканировать", "Получить одну страницу со сканера", self.scan_page),
            ("В PDF", "Сканировать одну или несколько страниц сразу в PDF", self.scan_to_pdf),
            ("Изображения", "Сканировать несколько страниц и сохранить их отдельными изображениями", self.scan_to_images),
            ("OCR", "Распознать текст на добавленных страницах", self.start_ocr),
            ("Макет", "Распознать сложную структуру документа", self.start_layout_parser),
        ]
        for label, tooltip, callback in actions:
            button = QPushButton(label)
            button.setToolTip(tooltip)
            button.clicked.connect(callback)
            toolbar.addWidget(button)

        toolbar.addSeparator()
        toolbar.addWidget(QLabel("Движок: "))
        self.engine_combo = QComboBox()
        self.engine_combo.addItem("Tesseract · быстрый локальный", "tesseract")
        self.engine_combo.addItem("PaddleOCR · нейросеть", "paddle")
        self.engine_combo.setMinimumWidth(220)
        toolbar.addWidget(self.engine_combo)

        toolbar.addWidget(QLabel("Языки: "))
        self.language_combo = QComboBox()
        self.language_combo.setEditable(True)
        self.language_combo.addItems(["rus+eng", "eng", "rus", "pol+eng", "deu+eng", "fra+eng"])
        self.language_combo.setCurrentText("rus+eng")
        self.language_combo.setToolTip("Коды языковых моделей Tesseract, например rus+eng")
        self.language_combo.setMinimumWidth(110)
        toolbar.addWidget(self.language_combo)

        toolbar.addSeparator()
        toolbar.addWidget(QLabel("Экспорт: "))
        self.format_combo = QComboBox()
        for label, suffix in FORMATS:
            display_suffix = ".png" if suffix == "scroll_png" else suffix
            self.format_combo.addItem(f"{label} ({display_suffix})", suffix)
        self.format_combo.setMinimumWidth(190)
        toolbar.addWidget(self.format_combo)
        export_button = QPushButton("Сохранить")
        export_button.setObjectName("primaryButton")
        export_button.clicked.connect(self.export_file)
        toolbar.addWidget(export_button)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(12, 12, 8, 12)
        left_head = QHBoxLayout()
        self.pages_label = QLabel("Страницы · 0")
        self.pages_label.setObjectName("sectionLabel")
        left_head.addWidget(self.pages_label)
        left_head.addStretch()
        remove_button = QPushButton("Удалить")
        remove_button.clicked.connect(self.remove_current_page)
        left_head.addWidget(remove_button)
        left_layout.addLayout(left_head)

        self.page_list = QListWidget()
        self.page_list.currentRowChanged.connect(self.show_page)
        left_layout.addWidget(self.page_list, 1)
        crop_row = QHBoxLayout()
        self.crop_button = QToolButton()
        self.crop_button.setText("Обрезать края")
        self.crop_button.setToolTip(
            "Автоматически убрать пустые поля и рамку сканера на текущей странице. "
            "Стрелка — обрезать все страницы."
        )
        self.crop_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.crop_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.crop_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.crop_button.clicked.connect(self.autocrop_current_page)
        crop_menu = QMenu(self.crop_button)
        crop_menu.addAction("Текущая страница", self.autocrop_current_page)
        crop_menu.addAction("Все страницы", self.autocrop_all_pages)
        crop_menu.addAction("Вернуть исходные края страницы", self.restore_current_edges)
        self.crop_button.setMenu(crop_menu)
        crop_row.addWidget(self.crop_button, 1)
        self.undo_button = QPushButton("Отменить")
        self.undo_button.setToolTip("Отменить последнюю обрезку (Ctrl+Z)")
        self.undo_button.clicked.connect(self.undo_stack.undo)
        self.undo_button.setEnabled(False)
        self.undo_stack.canUndoChanged.connect(self.undo_button.setEnabled)
        crop_row.addWidget(self.undo_button)
        left_layout.addLayout(crop_row)
        clear_button = QPushButton("Очистить проект")
        clear_button.clicked.connect(self.clear_pages)
        left_layout.addWidget(clear_button)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 12, 12, 12)
        self.tabs = QTabWidget()

        self.preview_scroll = QScrollArea()
        self.preview_scroll.setWidgetResizable(True)
        self.preview_label = QLabel("Добавьте сканы или отсканируйте страницу")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setMinimumSize(300, 300)
        self.preview_label.setObjectName("previewArea")
        self.preview_scroll.setWidget(self.preview_label)
        self.tabs.addTab(self.preview_scroll, "Просмотр страницы")

        self.text_editor = QPlainTextEdit()
        self.text_editor.setPlaceholderText(
            "Здесь появится распознанный текст. Его можно исправить перед экспортом."
        )
        self.text_editor.textChanged.connect(self.editor_changed)
        self.tabs.addTab(self.text_editor, "Текст и правка")
        right_layout.addWidget(self.tabs, 1)

        bottom = QHBoxLayout()
        self.status_label = QLabel("Готово к работе")
        bottom.addWidget(self.status_label, 1)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(240)
        self.progress.setTextVisible(True)
        self.progress.setValue(0)
        bottom.addWidget(self.progress)
        right_layout.addLayout(bottom)
        splitter.addWidget(right)
        splitter.setSizes([280, 1000])
        self.setCentralWidget(splitter)

        status = QStatusBar()
        status.showMessage("Scan Studio · локальная обработка документов")
        self.setStatusBar(status)

        self.setStyleSheet("""
            QMainWindow, QWidget { background: #f4f7fb; color: #182536; font-size: 13px; }
            QToolBar { background: #ffffff; border: 0; border-bottom: 1px solid #dce4ed; spacing: 7px; padding: 8px; }
            QPushButton { background: #ffffff; border: 1px solid #d4deea; border-radius: 8px; padding: 8px 12px; }
            QPushButton:hover { background: #edf3fa; border-color: #9eb3c9; }
            QToolButton { background: #ffffff; border: 1px solid #d4deea; border-radius: 8px; padding: 8px 12px; padding-right: 22px; }
            QToolButton:hover { background: #edf3fa; border-color: #9eb3c9; }
            QPushButton:disabled { color: #9aa7b6; }
            QPushButton#primaryButton { background: #174a78; color: white; border-color: #174a78; font-weight: 600; }
            QPushButton#primaryButton:hover { background: #236596; }
            QComboBox { background: white; border: 1px solid #d4deea; border-radius: 7px; padding: 6px; }
            QListWidget, QPlainTextEdit, QTabWidget::pane { background: white; border: 1px solid #dce4ed; border-radius: 9px; }
            QListWidget { padding: 5px; }
            QListWidget::item { padding: 10px 8px; border-radius: 6px; }
            QListWidget::item:selected { background: #dceaf7; color: #123e66; }
            QPlainTextEdit { padding: 12px; selection-background-color: #a8cae8; font-family: "Segoe UI", "DejaVu Sans", sans-serif; font-size: 14px; }
            QTabBar::tab { background: #e9eef4; border-radius: 6px; padding: 8px 14px; margin: 2px; }
            QTabBar::tab:selected { background: white; font-weight: 600; }
            QLabel#sectionLabel { font-size: 15px; font-weight: 700; }
            QLabel#previewArea { background: #e8edf3; color: #6b7a8b; border-radius: 8px; }
            QProgressBar { border: 1px solid #d4deea; border-radius: 6px; background: white; text-align: center; min-height: 18px; }
            QProgressBar::chunk { background: #2f7ab3; border-radius: 5px; }
            QStatusBar { background: white; border-top: 1px solid #dce4ed; }
        """)

    def _build_menu(self):
        menu = self.menuBar().addMenu("Файл")
        for title, callback in [
            ("Добавить файлы…", self.open_files),
            ("Сохранить результат…", self.export_file),
            ("Выход", self.close),
        ]:
            action = QAction(title, self)
            action.triggered.connect(callback)
            menu.addAction(action)

        edit_menu = self.menuBar().addMenu("Правка")
        self.undo_action = self.undo_stack.createUndoAction(self, "Отменить")
        self.undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        edit_menu.addAction(self.undo_action)
        self.redo_action = self.undo_stack.createRedoAction(self, "Повторить")
        self.redo_action.setShortcuts([QKeySequence.StandardKey.Redo, QKeySequence("Ctrl+Y")])
        edit_menu.addAction(self.redo_action)
        edit_menu.addSeparator()
        self.autocrop_action = QAction("Автообрезка краёв — текущая страница", self)
        self.autocrop_action.setShortcut(QKeySequence("Ctrl+Shift+K"))
        self.autocrop_action.triggered.connect(self.autocrop_current_page)
        edit_menu.addAction(self.autocrop_action)
        self.autocrop_all_action = QAction("Автообрезка краёв — все страницы", self)
        self.autocrop_all_action.triggered.connect(self.autocrop_all_pages)
        edit_menu.addAction(self.autocrop_all_action)
        self.restore_edges_action = QAction("Вернуть исходные края текущей страницы", self)
        self.restore_edges_action.triggered.connect(self.restore_current_edges)
        edit_menu.addAction(self.restore_edges_action)

        scan_menu = self.menuBar().addMenu("Сканирование")
        for title, callback in [
            ("Настройки сканера…", self.open_scanner_settings),
            ("Сканировать одну страницу", self.scan_page),
            ("Сканировать многостраничный документ в PDF…", self.scan_to_pdf),
            ("Сканировать многостраничный документ в изображения…", self.scan_to_images),
        ]:
            action = QAction(title, self)
            action.triggered.connect(callback)
            scan_menu.addAction(action)

        help_menu = self.menuBar().addMenu("Справка")
        about = QAction("О программе", self)
        about.triggered.connect(self.show_about)
        help_menu.addAction(about)

    def _set_ready(self, ready: bool):
        self.format_combo.setEnabled(ready)
        self.page_list.setEnabled(ready)
        self.tabs.setEnabled(ready)

    def _refresh_list(self, save_editor: bool = True):
        if save_editor:
            self._save_editor_to_page()
        selected = min(max(self.current_index, 0), len(self.pages) - 1) if self.pages else -1
        self.current_index = -1
        self.page_list.blockSignals(True)
        self.page_list.clear()
        for index, page in enumerate(self.pages, start=1):
            label = page.source or f"Страница {index}"
            self.page_list.addItem(QListWidgetItem(f"{index:03d}  ·  {label}"))
        self.pages_label.setText(f"Страницы · {len(self.pages)}")
        self.page_list.blockSignals(False)
        if self.pages:
            self.page_list.setCurrentRow(selected)
            self._set_ready(True)
        else:
            self.current_index = -1
            self.preview_label.setText("Добавьте сканы или отсканируйте страницу")
            self.preview_label.setPixmap(QPixmap())
            self.text_editor.clear()
            self._set_ready(False)

    def open_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Добавить документы", "",
            "Документы и изображения (*.pdf *.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp);;Все файлы (*)",
        )
        if not paths:
            return
        try:
            incoming = load_pages(paths)
            self._save_editor_to_page()
            self.pages.extend(incoming)
            self.current_index = len(self.pages) - len(incoming)
            self._refresh_list(save_editor=False)
            self.status_label.setText(f"Добавлено страниц: {len(incoming)}")
        except Exception as exc:
            QMessageBox.critical(self, "Не удалось открыть файл", str(exc))

    def scan_page(self):
        try:
            path = capture_from_scanner(self.scanner_settings)
            incoming = load_pages([path])
            for page in incoming:
                page.dpi_x = page.dpi_y = self.scanner_settings.resolution
            self._save_editor_to_page()
            self.pages.extend(incoming)
            self.current_index = len(self.pages) - 1
            self._refresh_list(save_editor=False)
            self.status_label.setText(f"Скан сохранён: {path}")
        except Exception as exc:
            QMessageBox.warning(self, "Сканирование", str(exc))

    def scan_to_pdf(self):
        """Scan one or more pages and save their visible images into one PDF."""
        suggested = str(Path.home() / "ScanStudio.pdf")
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Сканировать документ в PDF",
            suggested,
            "PDF-документ (*.pdf)",
        )
        if not path:
            return
        destination = Path(path)
        if destination.suffix.lower() != ".pdf":
            destination = destination.with_suffix(".pdf")

        self._save_editor_to_page()
        scanned_pages: list[ScanPage] = []
        self.status_label.setText("Ожидание сканера…")

        while True:
            try:
                image_path = capture_from_scanner(self.scanner_settings)
                batch = load_pages([image_path])
                for page in batch:
                    page.dpi_x = page.dpi_y = self.scanner_settings.resolution
                scanned_pages.extend(batch)
                self.pages.extend(batch)
                self.current_index = len(self.pages) - 1
                self._refresh_list(save_editor=False)
                self.status_label.setText(
                    f"Отсканировано страниц: {len(scanned_pages)}"
                )
            except Exception as exc:
                if not scanned_pages:
                    QMessageBox.warning(self, "Сканирование в PDF", str(exc))
                    return
                answer = QMessageBox.question(
                    self,
                    "Сканирование остановлено",
                    "Следующую страницу получить не удалось.\n"
                    "Сохранить уже отсканированные страницы в PDF?\n\n"
                    + str(exc),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if answer == QMessageBox.StandardButton.No:
                    return
                break

            answer = QMessageBox.question(
                self,
                "Следующая страница",
                f"Страница {len(scanned_pages)} отсканирована.\n"
                "Подготовьте следующую страницу и нажмите «Да».\n"
                "Нажмите «Нет», чтобы создать PDF.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                break

        try:
            save_scanned_pdf(
                scanned_pages,
                destination,
                dpi=self.scanner_settings.resolution,
            )
            self.status_label.setText(
                f"PDF создан: {destination.name} · страниц: {len(scanned_pages)}"
            )
            QMessageBox.information(
                self,
                "PDF создан",
                f"Сохранено страниц: {len(scanned_pages)}\n\n{destination}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Не удалось создать PDF", str(exc))

    def scan_to_images(self):
        """Scan one or more pages and save each page as a separate image file."""
        filters = "PNG (*.png);;JPEG (*.jpg *.jpeg);;WebP (*.webp)"
        path, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Сканировать документ в изображения",
            str(Path.home() / "ScanStudio.png"),
            filters,
            "PNG (*.png)",
        )
        if not path:
            return

        destination = Path(path)
        formats = {
            ".png": ("PNG", ".png"),
            ".jpg": ("JPEG", ".jpg"),
            ".jpeg": ("JPEG", ".jpg"),
            ".webp": ("WEBP", ".webp"),
        }
        selected_extension = (
            ".jpg" if selected_filter.startswith("JPEG")
            else ".webp" if selected_filter.startswith("WebP")
            else ".png"
        )
        image_format, extension = formats.get(
            destination.suffix.lower(),
            formats[selected_extension],
        )
        destination = destination.with_suffix(extension)

        self._save_editor_to_page()
        scanned_pages: list[ScanPage] = []
        self.status_label.setText("Ожидание сканера…")

        while True:
            try:
                image_path = capture_from_scanner(self.scanner_settings)
                batch = load_pages([image_path])
                for page in batch:
                    page.dpi_x = page.dpi_y = self.scanner_settings.resolution
                scanned_pages.extend(batch)
                self.pages.extend(batch)
                self.current_index = len(self.pages) - 1
                self._refresh_list(save_editor=False)
                self.status_label.setText(
                    f"Отсканировано страниц: {len(scanned_pages)}"
                )
            except Exception as exc:
                if not scanned_pages:
                    QMessageBox.warning(self, "Сканирование в изображения", str(exc))
                    return
                answer = QMessageBox.question(
                    self,
                    "Сканирование остановлено",
                    "Следующую страницу получить не удалось.\n"
                    "Сохранить уже отсканированные страницы в изображения?\n\n"
                    + str(exc),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if answer == QMessageBox.StandardButton.No:
                    return
                break

            answer = QMessageBox.question(
                self,
                "Следующая страница",
                f"Страница {len(scanned_pages)} отсканирована.\n"
                "Подготовьте следующую страницу и нажмите «Да».\n"
                "Нажмите «Нет», чтобы сохранить изображения.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                break

        try:
            folder = save_raster_pages(scanned_pages, destination, image_format)
            self.status_label.setText(
                f"Изображения сохранены: {len(scanned_pages)} · {folder.name}"
            )
            QMessageBox.information(
                self,
                "Сканирование завершено",
                f"Сохранено изображений: {len(scanned_pages)}\n\nПапка: {folder}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Не удалось сохранить изображения", str(exc))

    def show_page(self, row: int):
        if row < 0 or row >= len(self.pages):
            return
        self._save_editor_to_page()
        self.current_index = row
        page = self.pages[row]
        image = page.image.convert("RGB")
        raw = image.tobytes("raw", "RGB")
        qimage = QImage(raw, image.width, image.height, image.width * 3, QImage.Format.Format_RGB888).copy()
        pixmap = QPixmap.fromImage(qimage)
        self.preview_label.setPixmap(
            pixmap.scaled(
                self.preview_scroll.viewport().size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        self._changing_editor = True
        self.text_editor.setPlainText(page_text(page))
        self._changing_editor = False
        self.status_label.setText(
            f"Страница {row + 1} · {page.width} × {page.height} · {page.source}"
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if 0 <= self.current_index < len(self.pages):
            self.show_page(self.current_index)

    def _save_editor_to_page(self):
        if 0 <= self.current_index < len(self.pages) and not self._changing_editor:
            page = self.pages[self.current_index]
            current_text = self.text_editor.toPlainText()
            original_text = "\n".join(group_words_into_lines(page.words))
            page.edited_text = None if current_text == original_text else current_text

    def editor_changed(self):
        if not self._changing_editor:
            self._save_editor_to_page()

    def _page_states_changed(self):
        if 0 <= self.current_index < len(self.pages):
            row = self.current_index
            self.current_index = -1
            self.show_page(row)

    def _ocr_busy(self) -> bool:
        if self.ocr_worker and self.ocr_worker.isRunning():
            QMessageBox.information(self, "Автообрезка", "Дождитесь окончания распознавания.")
            return True
        return False

    def _autocrop(self, pages: list[ScanPage], title: str):
        self._save_editor_to_page()
        changes = []
        skipped = []
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for page in pages:
                before = page_state(page)
                detection = autocrop_page(page)
                if detection.found:
                    changes.append((page, before, page_state(page)))
                else:
                    skipped.append((page, detection.reason))
        finally:
            QApplication.restoreOverrideCursor()
        if changes:
            self.undo_stack.push(PageStateCommand(self, title, changes))
            self._page_states_changed()
        return changes, skipped

    def autocrop_current_page(self):
        if not (0 <= self.current_index < len(self.pages)):
            QMessageBox.information(self, "Автообрезка", "Сначала добавьте или отсканируйте страницу.")
            return
        if self._ocr_busy():
            return
        changes, skipped = self._autocrop([self.pages[self.current_index]], "Автообрезка краёв")
        if changes:
            self.status_label.setText("Края обрезаны. Отменить: Ctrl+Z или кнопка «Отменить».")
        else:
            reason = skipped[0][1] if skipped else ""
            self.status_label.setText("Страница не изменена")
            QMessageBox.information(self, "Автообрезка", f"{reason}\n\nСтраница оставлена без изменений.")

    def autocrop_all_pages(self):
        if not self.pages:
            QMessageBox.information(self, "Автообрезка", "Сначала добавьте или отсканируйте страницы.")
            return
        if self._ocr_busy():
            return
        changes, skipped = self._autocrop(list(self.pages), "Автообрезка краёв всех страниц")
        message = f"Обрезано страниц: {len(changes)} из {len(self.pages)}."
        if skipped:
            numbers = [str(self.pages.index(page) + 1) for page, _ in skipped if page in self.pages]
            message += (
                f"\nБез изменений: {len(skipped)} (стр. {', '.join(numbers)}) — "
                "лишних полей нет или края не удалось определить надёжно."
            )
        if changes:
            message += "\n\nОтменить обрезку всех страниц сразу: Ctrl+Z или кнопка «Отменить»."
        self.status_label.setText(f"Автообрезка: {len(changes)} из {len(self.pages)}")
        QMessageBox.information(self, "Автообрезка", message)

    def restore_current_edges(self):
        if not (0 <= self.current_index < len(self.pages)):
            return
        page = self.pages[self.current_index]
        original = None
        for index in range(self.undo_stack.index()):
            command = self.undo_stack.command(index)
            if isinstance(command, PageStateCommand):
                original = next((before for changed, before, _ in command.changes if changed is page), original)
                if original is not None:
                    break
        if original is None or original.image is page.image:
            QMessageBox.information(self, "Исходные края", "Эта страница не обрезалась.")
            return
        self._save_editor_to_page()
        before = page_state(page)
        restore_page_state(page, original)
        self.undo_stack.push(PageStateCommand(self, "Возврат исходных краёв", [(page, before, page_state(page))]))
        self._page_states_changed()
        self.status_label.setText("Исходные края страницы восстановлены")

    def remove_current_page(self):
        row = self.page_list.currentRow()
        if row < 0 or row >= len(self.pages):
            return
        self._save_editor_to_page()
        del self.pages[row]
        self.current_index = min(row, len(self.pages) - 1)
        self._refresh_list(save_editor=False)

    def clear_pages(self):
        if not self.pages:
            return
        answer = QMessageBox.question(self, "Очистить проект", "Удалить все добавленные страницы?")
        if answer == QMessageBox.StandardButton.Yes:
            self.pages.clear()
            self.undo_stack.clear()
            self.current_index = -1
            self._refresh_list(save_editor=False)
            self.status_label.setText("Проект очищен")

    def start_ocr(self):
        if not self.pages:
            QMessageBox.information(self, "Распознавание", "Сначала добавьте или отсканируйте страницы.")
            return
        if self.ocr_worker and self.ocr_worker.isRunning():
            return
        self._save_editor_to_page()
        engine = self.engine_combo.currentData()
        languages = self.language_combo.currentText().strip() or "rus+eng"
        self.progress.setRange(0, len(self.pages))
        self.progress.setValue(0)
        self.status_label.setText("Распознавание страниц…")
        self.ocr_worker = OCRWorker(self.pages.copy(), engine, languages)
        self.ocr_worker.progress.connect(self._ocr_progress)
        self.ocr_worker.completed.connect(self._ocr_completed)
        self.ocr_worker.failed.connect(self._worker_failed)
        self.ocr_worker.start()

    def _ocr_progress(self, done: int, total: int):
        self.progress.setMaximum(total)
        self.progress.setValue(done)
        self.status_label.setText(f"Распознано страниц: {done} / {total}")

    def _ocr_completed(self, results):
        for index, words in results:
            if index < len(self.pages):
                self.pages[index].words = words
                self.pages[index].edited_text = None
        self.progress.setValue(len(self.pages))
        self._refresh_list(save_editor=False)
        self.status_label.setText("Распознавание завершено. Проверьте текст перед экспортом.")
        QMessageBox.information(self, "Готово", "Распознавание завершено. Текст можно исправить во вкладке «Текст и правка».")

    def _worker_failed(self, message: str):
        self.progress.setValue(0)
        self.status_label.setText("Обработка не завершена")
        QMessageBox.critical(self, "Ошибка обработки", message)

    def start_layout_parser(self):
        if not self.pages:
            QMessageBox.information(self, "Умный разбор", "Сначала добавьте документ.")
            return
        if self.layout_worker and self.layout_worker.isRunning():
            return
        destination = QFileDialog.getExistingDirectory(self, "Папка для результатов PaddleOCR-VL")
        if not destination:
            return
        self._save_editor_to_page()
        self.status_label.setText("PaddleOCR-VL анализирует структуру документа…")
        self.layout_worker = LayoutWorker(self.pages.copy(), destination)
        self.layout_worker.completed.connect(self._layout_completed)
        self.layout_worker.failed.connect(self._worker_failed)
        self.layout_worker.start()

    def _layout_completed(self, destination: str):
        self.status_label.setText("Разбор структуры завершён")
        QMessageBox.information(
            self, "Умный разбор завершён",
            "PaddleOCR-VL сохранил результаты разбора (Markdown/структурированные данные) в папку:\n"
            + destination,
        )

    def export_file(self):
        if not self.pages:
            QMessageBox.information(self, "Экспорт", "Нет страниц для экспорта.")
            return
        self._save_editor_to_page()
        suffix = self.format_combo.currentData()
        label = self.format_combo.currentText()
        file_suffix = ".pdf" if suffix == ".pdfa" else ".png" if suffix == "scroll_png" else suffix
        name = f"scan-studio{file_suffix}"
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить документ", name, f"{label} (*{file_suffix});;Все файлы (*)"
        )
        if not path:
            return
        destination = Path(path)
        if not destination.suffix:
            destination = destination.with_suffix(file_suffix)
        try:
            result = export_document(
                self.pages,
                destination,
                languages=self.language_combo.currentText().strip() or "eng",
                format_override=suffix,
            )
            if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
                QMessageBox.information(self, "Экспорт завершён", f"Страницы сохранены в:\n{result}")
            else:
                QMessageBox.information(self, "Экспорт завершён", f"Файл создан:\n{result}")
            self.status_label.setText(f"Экспортировано: {destination.name}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка экспорта", str(exc))

    def show_about(self):
        QMessageBox.about(
            self,
            "О Scan Studio",
            "<h2>Scan Studio 0.4.0</h2>"
            "<p>Локальное сканирование, OCR и экспорт документов.</p>"
            "<p>Движки: Tesseract, PaddleOCR; расширенный разбор: PaddleOCR-VL; "
            "PDF/A: OCRmyPDF.</p>"
            "<p>Документы обрабатываются на этом компьютере. Облачная отправка не используется.</p>"
            "<p>Лицензия приложения: GNU GPL v3 or later.</p>",
        )


def run():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Scan Studio")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run())
