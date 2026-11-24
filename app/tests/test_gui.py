import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QSettings
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from pypdf import PdfReader

from image_to_pdf import convert_images_to_pdf
from image_to_pdf_dialog import ImageToPdfDialog
from pdf_reader import MainWindow
from tests.make_sample import create_sample


def test_gui_open_navigate_zoom_search_and_sidebar(tmp_path):
    app = QApplication.instance() or QApplication([])
    sample = create_sample(tmp_path / "sample.pdf")
    window = MainWindow(
        settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    )
    assert window.image_to_pdf_action.text() == "图片转 PDF"
    assert window.pdf_tools_action.text() == "PDF 工具"
    assert window.open_path(sample)
    app.processEvents()

    assert window.document.page_count == 3
    assert window.thumbnails.count() == 3
    assert window.outline.topLevelItemCount() == 3
    assert window.annotations.topLevelItemCount() >= 3

    window.go_to_page(1)
    assert window.page_index == 1
    assert window.page_spin.value() == 2
    assert not window.page_label.pixmap().isNull()

    window.zoom_combo.setCurrentIndex(4)
    app.processEvents()
    assert not window.fit_width
    assert window.zoom == 1.0

    window.search_box.setText("needle")
    window.run_search()
    assert window.search_results.count() == 1
    window._search_hit_clicked(window.search_results.item(0))
    assert window.page_index == 1

    window.close()
    app.processEvents()


def test_reading_tools_recent_files_and_print_to_pdf(tmp_path):
    app = QApplication.instance() or QApplication([])
    sample = create_sample(tmp_path / "reader-tools.pdf")
    settings = QSettings(str(tmp_path / "reader-settings.ini"), QSettings.IniFormat)
    window = MainWindow(settings=settings)
    assert window.open_path(sample)
    app.processEvents()
    assert window.recent_files[0] == os.path.abspath(sample)
    assert window.recent_menu.actions()

    window.go_to_page(1)
    window.copy_current_page_text()
    assert "needle" in QApplication.clipboard().text().lower()
    window.zoom_combo.setCurrentIndex(4)
    app.processEvents()
    before = window.page_label.pixmap().size()
    window.rotate_view(90)
    after = window.page_label.pixmap().size()
    assert (after.width(), after.height()) == (before.height(), before.width())
    window.zoom_combo.setCurrentIndex(1)
    assert window.fit_page and not window.fit_width

    printed = tmp_path / "printed.pdf"
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(str(printed))
    window.print_to_printer(printer)
    assert len(PdfReader(printed).pages) == 3
    window.clear_recent_files()
    assert not window.recent_files
    window.close()
    app.processEvents()


def test_image_to_pdf_dialog_reorders_and_converts(tmp_path):
    app = QApplication.instance() or QApplication([])
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    Image.new("RGB", (120, 80), "red").save(first)
    Image.new("RGB", (80, 120), "blue").save(second)
    dialog = ImageToPdfDialog()
    dialog.add_image_paths([first, second])
    assert dialog.image_paths() == [first, second]

    dialog.image_list.setCurrentRow(1)
    dialog.move_selected(-1)
    assert dialog.image_paths() == [second, first]
    dialog.page_mode_combo.setCurrentIndex(1)
    output = tmp_path / "dialog-output.pdf"
    dialog.output_edit.setText(str(output))
    dialog.convert()

    assert dialog.result() == QDialog.Accepted
    assert dialog.result_path == output
    reader = PdfReader(output)
    assert len(reader.pages) == 2
    assert float(reader.pages[0].mediabox.height) > float(reader.pages[0].mediabox.width)
    dialog.close()
    app.processEvents()


def test_conversion_can_replace_pdf_currently_open_in_main_window(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "replacement.png"
    output = tmp_path / "currently-open.pdf"
    Image.new("RGB", (160, 100), "green").save(source)
    convert_images_to_pdf([source], output)

    window = MainWindow(
        settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    )
    assert window.open_path(output)
    app.processEvents()
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.Yes,
    )
    dialog = ImageToPdfDialog(window, before_save=window._release_document_for_save)
    dialog.add_image_paths([source])
    dialog.output_edit.setText(str(output))
    dialog.convert()

    assert dialog.result() == QDialog.Accepted
    assert window.document is None
    assert len(PdfReader(output).pages) == 1
    assert window.open_path(output)
    window.close()
    app.processEvents()
