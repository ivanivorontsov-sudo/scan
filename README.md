# Scan Studio

**Scan Studio** — desktop-программа для сканирования бумажных документов, OCR и экспорта в редактируемые и архивные форматы. Сканы и распознанный текст не отправляются в облако.

> Это первая версия исходного проекта. До начала разработки репозиторий содержал только лицензию, поэтому приложение создано как самостоятельный кроссплатформенный Python/Qt-проект.

## Возможности

- Импорт PDF, PNG, JPEG, BMP, TIFF (в том числе многостраничного) и WebP.
- Получение сканов через Windows WIA или Linux SANE/scanimage.
- Пакетное распознавание всех страниц с координатами слов и оценкой уверенности.
- Предобработка: выравнивание наклона, повышение контраста и шумоподавление.
- Резервный локальный движок Tesseract и дополнительный PaddleOCR.
- Умный разбор сложных PDF и изображений через PaddleOCR-VL 1.8: структура документа, порядок чтения, таблицы и формулы; результат сохраняется в Markdown/структурированные файлы.
- Ручная проверка и исправление распознанного текста перед экспортом.
- Экспорт в поисковый PDF с невидимым текстовым слоем, DOCX, TXT, Markdown, HTML, JSON, XLSX, CSV, RTF, EPUB, многостраничный TIFF, PNG, JPEG и WebP.
- Экспорт PDF/A через OCRmyPDF (при установленном OCRmyPDF, Tesseract и Ghostscript).

## Стек OCR

| Компонент | Задача | Лицензия |
|---|---|---|
| [Tesseract](https://github.com/tesseract-ocr/tesseract) | Локальное OCR, языковые модели и координаты слов | Apache-2.0 |
| [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) | Нейросетевое распознавание текстовых областей | Apache-2.0 |
| [PaddleOCR-VL](https://github.com/PaddlePaddle/PaddleOCR) | Анализ структуры, таблиц, формул и порядка чтения | Apache-2.0 |
| [OCRmyPDF](https://github.com/ocrmypdf/OCRmyPDF) | Поисковый PDF, поворот/выравнивание страниц и PDF/A | MPL-2.0 |

Нет одного открытого движка, который одинаково хорошо заменяет весь ABBYY FineReader во всех задачах. Для сложной вёрстки, таблиц и формул рекомендуется PaddleOCR-VL. Это тяжёлый дополнительный режим: при первом запуске он загружает модели, а скорость локальной обработки зависит от компьютера. Обычный Tesseract легче и быстрее.

Официальная документация:
- [PaddleOCR 3.x](https://github.com/PaddlePaddle/PaddleOCR)
- [PaddleOCR-VL 1.8: локальный разбор PDF](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/algorithm/PaddleOCR-VL/PaddleOCR-VL-1.8.en.md)
- [OCRmyPDF](https://github.com/ocrmypdf/OCRmyPDF)
- [Tesseract](https://github.com/tesseract-ocr/tesseract)

## Готовый установщик Windows

GitHub Actions собирает самораспаковывающийся установщик Inno Setup: **ScanStudio-Setup-0.1.0.exe**. В установщик включены приложение и его Python-зависимости, Tesseract OCR, языковые модели `rus` и `eng`, PaddleOCR/PaddlePaddle и прогретые OCR-модели для русского и английского, OCRmyPDF и Ghostscript для PDF/A. На обычном Windows-компьютере отдельно устанавливать Python, Tesseract или Ghostscript не требуется.

Получить установщик:
1. Откройте вкладку [Actions](https://github.com/ivanivorontsov-sudo/scan/actions).
2. Выберите последний успешный запуск **Build Scan Studio Windows Installer**.
3. В блоке Artifacts скачайте `ScanStudio-Windows-Setup` и распакуйте ZIP с EXE.

После создания тега вида `v0.1.0` CI также опубликует GitHub Release с этим установщиком.

**Примечание о PaddleOCR-VL:** код встроен в программу, но его большая модель анализа макета не включена в установщик. При первом использовании команды «Умный разбор макета» модель будет загружена в локальный кэш пользователя. Основное OCR (Tesseract и PaddleOCR для русского/английского), а также PDF/A уже входят в установщик и работают локально.

## Установка

Требования: Python 3.10+, Windows 10/11, Linux или macOS. Для обычного OCR необходим системный Tesseract и языковые данные rus и eng.

Примеры установки Tesseract:
- Windows: установите Tesseract OCR, добавьте папку программы в PATH и установите данные rus и eng.
- Debian/Ubuntu: sudo apt install tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng sane-utils
- macOS: brew install tesseract

Клонирование и установка:

    git clone https://github.com/ivanivorontsov-sudo/scan.git
    cd scan
    python -m venv .venv

Windows:
    .venv\Scripts\activate
    python -m pip install --upgrade pip
    python -m pip install -e .

Linux/macOS:
    source .venv/bin/activate
    python -m pip install --upgrade pip
    python -m pip install -e .

Запуск:
    python main.py
или:
    python -m scan_app

Дополнительные движки:
    python -m pip install "scan-studio[paddle]"
    python -m pip install "scan-studio[pdfa]"

Для экспорта PDF/A дополнительно нужны Ghostscript и Tesseract с установленными языками. Для Windows WIA может понадобиться pywin32:
    python -m pip install pywin32

## Экспорт и важные ограничения

- **PDF**: исходное изображение страницы сохраняется в фоне, OCR-текст добавляется невидимым слоем для поиска и копирования.
- **PDF/A**: формируется OCRmyPDF с движком Tesseract. Если OCRmyPDF или Ghostscript отсутствует, программа сообщит об этом и не создаст файл с ложной маркировкой PDF/A.
- **DOCX**: содержит изображение оригинальной страницы и распознанный редактируемый текст. Это сохраняет визуальный эталон, но не гарантирует точное восстановление колонок и таблиц как в ABBYY.
- **XLSX/CSV/JSON**: включают координаты слов и оценки уверенности там, где движок их возвращает.
- **PaddleOCR-VL**: отдельный режим сохраняет структурированный результат в выбранную папку. Для первого запуска может понадобиться загрузка весов моделей.

Точность OCR зависит от разрешения, резкости, перекоса, языка, шрифта и состояния оригинала. Проверяйте распознанные цифры, имена и даты по исходному скану.

## Сборка

    python -m pip install -e ".[build]"
    pyinstaller --clean --noconfirm --windowed --name "Scan Studio" main.py

Готовая папка приложения появится в dist/. GitHub Actions запускает базовые проверки и собирает приложение для Windows, Linux и macOS. Системный Tesseract, языковые данные, Ghostscript и модели PaddleOCR следует устанавливать или комплектовать отдельно с учётом лицензий и размера.

## Приватность

Распознавание и конвертация выполняются локально. Scan Studio не содержит телеметрии, регистрации или облачной загрузки документов. PaddleOCR может скачать модели при первом использовании; сами пользовательские документы остаются на компьютере.

## Лицензия

Scan Studio распространяется под GNU GPL v3 или более поздней версией — см. [LICENSE](LICENSE). Сторонние библиотеки сохраняют собственные лицензии.