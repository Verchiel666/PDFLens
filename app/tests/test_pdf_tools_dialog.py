import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from pypdf import PdfReader

from pdf_tools_dialog import PdfToolsDialog
from tests.make_sample import create_sample


def test_merge_dialog_outputs_combined_pdf(tmp_path):
    app = QApplication.instance() or QApplication([])
    sample = create_sample(tmp_path / "sample.pdf")
    dialog = PdfToolsDialog(current_pdf=sample)
    dialog.add_merge_paths([sample, sample])
    assert dialog.merge_list.count() == 2
    output = tmp_path / "dialog-merged.pdf"
    dialog.merge_output.setText(str(output))
    dialog.run_current()
    assert dialog.result() == QDialog.Accepted
    assert len(PdfReader(output).pages) == 6
    dialog.close()
    dialog.deleteLater()
    app.processEvents()


def test_page_dialog_extracts_requested_pages(tmp_path):
    app = QApplication.instance() or QApplication([])
    sample = create_sample(tmp_path / "sample.pdf")
    dialog = PdfToolsDialog(current_pdf=sample)
    dialog.tabs.setCurrentIndex(1)
    dialog.pages_range.setText("2-3")
    output = tmp_path / "dialog-pages.pdf"
    dialog.pages_output.setText(str(output))
    dialog.run_current()
    assert dialog.result() == QDialog.Accepted
    assert len(PdfReader(output).pages) == 2
    dialog.close()
    dialog.deleteLater()
    app.processEvents()


def test_export_dialog_writes_images(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    sample = create_sample(tmp_path / "sample.pdf")
    dialog = PdfToolsDialog(current_pdf=sample)
    dialog.tabs.setCurrentIndex(2)
    dialog.export_range.setText("1")
    output = tmp_path / "exported"
    output.mkdir()
    dialog.export_output.setText(str(output))
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)
    dialog.run_current()
    assert len(dialog.result_images) == 1
    assert dialog.result_images[0].is_file()
    dialog.close()
    dialog.deleteLater()
    app.processEvents()
