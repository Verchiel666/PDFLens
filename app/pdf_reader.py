from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, QPoint, QRect, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QFont, QIcon, QKeySequence, QPainter, QPixmap, QTransform
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from image_to_pdf_dialog import ImageToPdfDialog
from pdf_document import OutlineItem, PdfDocument, PdfDocumentError
from pdf_tools_dialog import PdfToolsDialog


class MainWindow(QMainWindow):
    ZOOM_LEVELS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0)

    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self.document: PdfDocument | None = None
        self.page_index = 0
        self.zoom = 1.0
        self.fit_width = True
        self.fit_page = False
        self.view_rotation = 0
        self.settings = settings or QSettings("PDFLens", "PDFLens")
        stored_recent = self.settings.value("recentFiles", [])
        if isinstance(stored_recent, str):
            stored_recent = [stored_recent]
        self.recent_files = [str(path) for path in (stored_recent or [])][:8]
        self.setWindowTitle("PDFLens - 独立 PDF 阅读器")
        self.resize(1280, 860)
        self._build_ui()
        self._build_actions()
        self._update_recent_menu()
        self._update_controls()

    def _build_ui(self) -> None:
        self.tabs = QTabWidget()
        self.thumbnails = QListWidget()
        self.thumbnails.setViewMode(QListWidget.IconMode)
        self.thumbnails.setIconSize(QSize(150, 150))
        self.thumbnails.setResizeMode(QListWidget.Adjust)
        self.thumbnails.setMovement(QListWidget.Static)
        self.thumbnails.setSpacing(8)
        self.thumbnails.itemClicked.connect(self._thumbnail_clicked)
        self.tabs.addTab(self.thumbnails, "缩略图")

        self.outline = QTreeWidget()
        self.outline.setHeaderLabels(["目录"])
        self.outline.itemClicked.connect(self._outline_clicked)
        self.tabs.addTab(self.outline, "目录")

        self.annotations = QTreeWidget()
        self.annotations.setHeaderLabels(["页", "类型", "内容 / 字段"])
        self.annotations.setColumnWidth(0, 45)
        self.annotations.setColumnWidth(1, 80)
        self.annotations.itemClicked.connect(self._annotation_clicked)
        self.tabs.addTab(self.annotations, "注释 / 表单")

        self.search_results = QListWidget()
        self.search_results.itemClicked.connect(self._search_hit_clicked)
        self.tabs.addTab(self.search_results, "搜索结果")

        self.page_label = QLabel("打开一个 PDF 文件开始阅读")
        self.page_label.setAlignment(Qt.AlignCenter)
        self.page_label.setMinimumSize(240, 320)
        self.page_label.setStyleSheet("background: white; color: #555;")
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.page_label)
        self.scroll.setWidgetResizable(False)
        self.scroll.setStyleSheet("QScrollArea { background: #d9dde3; border: 0; }")

        splitter = QSplitter()
        splitter.addWidget(self.tabs)
        splitter.addWidget(self.scroll)
        splitter.setSizes([285, 995])
        splitter.setCollapsible(1, False)
        self.setCentralWidget(splitter)
        self.statusBar().showMessage("就绪")

    def _build_actions(self) -> None:
        toolbar = self.addToolBar("主工具栏")
        toolbar.setMovable(False)

        self.open_action = QAction("打开", self)
        self.open_action.setShortcut(QKeySequence.Open)
        self.open_action.triggered.connect(self.open_dialog)
        toolbar.addAction(self.open_action)

        self.image_to_pdf_action = QAction("图片转 PDF", self)
        self.image_to_pdf_action.setShortcut("Ctrl+I")
        self.image_to_pdf_action.triggered.connect(self.open_image_to_pdf)
        toolbar.addAction(self.image_to_pdf_action)

        self.pdf_tools_action = QAction("PDF 工具", self)
        self.pdf_tools_action.setShortcut("Ctrl+M")
        self.pdf_tools_action.triggered.connect(self.open_pdf_tools)
        toolbar.addAction(self.pdf_tools_action)

        self.prev_action = QAction("上一页", self)
        self.prev_action.setShortcut(QKeySequence.MoveToPreviousPage)
        self.prev_action.triggered.connect(lambda: self.go_to_page(self.page_index - 1))
        toolbar.addAction(self.prev_action)

        self.next_action = QAction("下一页", self)
        self.next_action.setShortcut(QKeySequence.MoveToNextPage)
        self.next_action.triggered.connect(lambda: self.go_to_page(self.page_index + 1))
        toolbar.addAction(self.next_action)

        self.page_spin = QSpinBox()
        self.page_spin.setMinimum(1)
        self.page_spin.setSuffix(" / 0")
        self.page_spin.valueChanged.connect(self._page_spin_changed)
        toolbar.addWidget(self.page_spin)

        self.zoom_out_action = QAction("缩小", self)
        self.zoom_out_action.setShortcut(QKeySequence.ZoomOut)
        self.zoom_out_action.triggered.connect(lambda: self._step_zoom(-1))
        toolbar.addAction(self.zoom_out_action)

        self.zoom_combo = QComboBox()
        self.zoom_combo.addItem("适应宽度")
        self.zoom_combo.addItem("适应页面")
        for level in self.ZOOM_LEVELS:
            self.zoom_combo.addItem(f"{level * 100:.0f}%")
        self.zoom_combo.currentIndexChanged.connect(self._zoom_changed)
        toolbar.addWidget(self.zoom_combo)

        self.zoom_in_action = QAction("放大", self)
        self.zoom_in_action.setShortcut(QKeySequence.ZoomIn)
        self.zoom_in_action.triggered.connect(lambda: self._step_zoom(1))
        toolbar.addAction(self.zoom_in_action)

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("搜索全文…")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.setMaximumWidth(280)
        self.search_box.returnPressed.connect(self.run_search)
        toolbar.addWidget(self.search_box)
        self.search_action = QAction("搜索", self)
        self.search_action.setShortcut(QKeySequence.Find)
        self.search_action.triggered.connect(self._focus_search)
        self.addAction(self.search_action)
        toolbar.addAction("搜索", self.run_search)

        self.print_action = QAction("打印…", self)
        self.print_action.setShortcut(QKeySequence.Print)
        self.print_action.triggered.connect(self.print_document)
        self.copy_text_action = QAction("复制本页文本", self)
        self.copy_text_action.setShortcut("Ctrl+Shift+C")
        self.copy_text_action.triggered.connect(self.copy_current_page_text)
        self.rotate_view_action = QAction("顺时针旋转视图", self)
        self.rotate_view_action.setShortcut("Ctrl+R")
        self.rotate_view_action.triggered.connect(lambda: self.rotate_view(90))
        self.full_screen_action = QAction("全屏阅读", self)
        self.full_screen_action.setShortcut("F11")
        self.full_screen_action.triggered.connect(self.toggle_full_screen)

        file_menu = self.menuBar().addMenu("文件(&F)")
        file_menu.addAction(self.open_action)
        self.recent_menu = file_menu.addMenu("最近文件")
        file_menu.addAction(self.print_action)
        file_menu.addSeparator()
        file_menu.addAction("退出", self.close)
        tools_menu = self.menuBar().addMenu("工具(&T)")
        tools_menu.addAction(self.image_to_pdf_action)
        tools_menu.addAction(self.pdf_tools_action)
        view_menu = self.menuBar().addMenu("视图(&V)")
        view_menu.addAction(self.rotate_view_action)
        view_menu.addAction(self.copy_text_action)
        view_menu.addAction(self.full_screen_action)

    def open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "打开 PDF", "", "PDF 文件 (*.pdf)")
        if path:
            self.open_path(path)

    def open_image_to_pdf(self) -> None:
        dialog = ImageToPdfDialog(self, before_save=self._release_document_for_save)
        if dialog.exec() and dialog.result_path is not None:
            saved_path = dialog.result_path
            if self.open_path(saved_path):
                QTimer.singleShot(
                    0,
                    lambda: self.statusBar().showMessage(f"图片转 PDF 已保存：{saved_path}"),
                )

    def open_pdf_tools(self) -> None:
        current = self.document.path if self.document is not None else None
        dialog = PdfToolsDialog(
            self,
            current_pdf=current,
            before_save=self._release_document_for_save,
        )
        if dialog.exec() and dialog.result_pdf is not None:
            saved_path = dialog.result_pdf
            if self.open_path(saved_path):
                QTimer.singleShot(
                    0,
                    lambda: self.statusBar().showMessage(f"PDF 工具已保存：{saved_path}"),
                )

    def _remember_path(self, path: str | Path) -> None:
        normalized = os.path.abspath(path)
        self.recent_files = [item for item in self.recent_files if item != normalized]
        self.recent_files.insert(0, normalized)
        self.recent_files = self.recent_files[:8]
        self.settings.setValue("recentFiles", self.recent_files)
        self.settings.sync()
        self._update_recent_menu()

    def _update_recent_menu(self) -> None:
        self.recent_menu.clear()
        for path in self.recent_files:
            action = self.recent_menu.addAction(path)
            action.triggered.connect(lambda checked=False, value=path: self.open_path(value))
        if self.recent_files:
            self.recent_menu.addSeparator()
            self.recent_menu.addAction("清空最近文件", self.clear_recent_files)
        else:
            empty = self.recent_menu.addAction("（暂无）")
            empty.setEnabled(False)

    def clear_recent_files(self) -> None:
        self.recent_files.clear()
        self.settings.remove("recentFiles")
        self.settings.sync()
        self._update_recent_menu()

    def _release_document_for_save(self, output_path: str | Path) -> None:
        if self.document is None:
            return
        current = os.path.normcase(os.path.abspath(self.document.path))
        output = os.path.normcase(os.path.abspath(output_path))
        if current != output:
            return
        self.document.close()
        self.document = None
        self._rebuild_sidebar()
        self.page_label.clear()
        self.page_label.setText("正在保存新的 PDF…")
        self.page_label.resize(640, 480)
        self.setWindowTitle("PDFLens - 独立 PDF 阅读器")
        self._update_controls()

    def open_path(self, path: str | Path) -> bool:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            document = PdfDocument(path)
            if self.document is not None:
                self.document.close()
            self.document = document
            self.page_index = 0
            self.fit_width = True
            self.fit_page = False
            self.view_rotation = 0
            self.zoom_combo.blockSignals(True)
            self.zoom_combo.setCurrentIndex(0)
            self.zoom_combo.blockSignals(False)
            self.setWindowTitle(f"{document.path.name} - PDFLens")
            self._remember_path(document.path)
            self._rebuild_sidebar()
            self._update_controls()
            QTimer.singleShot(0, self.render_current_page)
            return True
        except (PdfDocumentError, OSError) as exc:
            QMessageBox.critical(self, "无法打开 PDF", str(exc))
            self.statusBar().showMessage("打开失败")
            return False
        finally:
            QApplication.restoreOverrideCursor()

    def _rebuild_sidebar(self) -> None:
        self.thumbnails.clear()
        self.outline.clear()
        self.annotations.clear()
        self.search_results.clear()
        if self.document is None:
            return
        for index in range(self.document.page_count):
            width, height = self.document.page_size(index)
            scale = min(150 / width, 150 / height)
            image = self.document.render_page(index, scale)
            item = QListWidgetItem(QIcon(QPixmap.fromImage(image)), f"第 {index + 1} 页")
            item.setData(Qt.UserRole, index)
            item.setTextAlignment(Qt.AlignCenter)
            self.thumbnails.addItem(item)
        self._add_outline_items(self.outline.invisibleRootItem(), self.document.outline())
        for annotation in self.document.annotations():
            details = annotation.contents or annotation.title
            if annotation.subtype == "Widget":
                details = f"{annotation.title or '未命名字段'} · {annotation.field_type or '字段'} = {annotation.value}"
            item = QTreeWidgetItem(
                [str(annotation.page_index + 1), annotation.subtype, details or "（无文本内容）"]
            )
            item.setData(0, Qt.UserRole, annotation.page_index)
            item.setToolTip(2, details)
            self.annotations.addTopLevelItem(item)
        self.tabs.setTabText(2, f"注释 / 表单 ({self.annotations.topLevelItemCount()})")

    def _add_outline_items(self, parent: QTreeWidgetItem, items: list[OutlineItem]) -> None:
        for outline_item in items:
            item = QTreeWidgetItem([outline_item.title])
            item.setData(0, Qt.UserRole, outline_item.page_index)
            parent.addChild(item)
            self._add_outline_items(item, outline_item.children)

    def _update_controls(self) -> None:
        enabled = self.document is not None
        for action in (
            self.prev_action,
            self.next_action,
            self.zoom_out_action,
            self.zoom_in_action,
            self.print_action,
            self.copy_text_action,
            self.rotate_view_action,
        ):
            action.setEnabled(enabled)
        self.page_spin.setEnabled(enabled)
        self.zoom_combo.setEnabled(enabled)
        self.search_box.setEnabled(enabled)
        if self.document is not None:
            count = self.document.page_count
            self.page_spin.setMaximum(count)
            self.page_spin.setSuffix(f" / {count}")
            self.prev_action.setEnabled(self.page_index > 0)
            self.next_action.setEnabled(self.page_index < count - 1)
        else:
            self.page_spin.setMaximum(1)
            self.page_spin.setSuffix(" / 0")

    def _page_spin_changed(self, value: int) -> None:
        self.go_to_page(value - 1)

    def go_to_page(self, page_index: int) -> None:
        if self.document is None or not 0 <= page_index < self.document.page_count:
            return
        self.page_index = page_index
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(page_index + 1)
        self.page_spin.blockSignals(False)
        self.render_current_page()
        self.thumbnails.setCurrentRow(page_index, QItemSelectionModel.ClearAndSelect)
        self._update_controls()

    def render_current_page(self) -> None:
        if self.document is None:
            return
        try:
            width, height = self.document.page_size(self.page_index)
            if self.view_rotation % 180:
                width, height = height, width
            if self.fit_page:
                scale = max(
                    0.1,
                    min(
                        (self.scroll.viewport().width() - 24) / width,
                        (self.scroll.viewport().height() - 24) / height,
                    ),
                )
            elif self.fit_width:
                scale = max(0.1, (self.scroll.viewport().width() - 24) / width)
            else:
                scale = self.zoom
            image = self.document.render_page(self.page_index, scale)
            if self.view_rotation:
                image = image.transformed(
                    QTransform().rotate(self.view_rotation), Qt.SmoothTransformation
                )
            pixmap = QPixmap.fromImage(image)
            self.page_label.setPixmap(pixmap)
            self.page_label.resize(pixmap.size())
            self.statusBar().showMessage(
                f"第 {self.page_index + 1}/{self.document.page_count} 页 · {scale * 100:.0f}% · {self.document.path.name}"
            )
        except Exception as exc:
            self.statusBar().showMessage(f"渲染失败：{exc}")

    def _zoom_changed(self, index: int) -> None:
        if self.document is None:
            return
        self.fit_width = index == 0
        self.fit_page = index == 1
        if not self.fit_width and not self.fit_page:
            self.zoom = self.ZOOM_LEVELS[index - 2]
        self.render_current_page()

    def _step_zoom(self, direction: int) -> None:
        if self.document is None:
            return
        current = min(
            range(len(self.ZOOM_LEVELS)),
            key=lambda index: abs(self.ZOOM_LEVELS[index] - self.zoom),
        )
        target = max(0, min(len(self.ZOOM_LEVELS) - 1, current + direction))
        self.zoom_combo.setCurrentIndex(target + 2)

    def rotate_view(self, angle: int) -> None:
        if self.document is None:
            return
        self.view_rotation = (self.view_rotation + angle) % 360
        self.render_current_page()

    def copy_current_page_text(self) -> None:
        if self.document is None:
            return
        text = self.document.page_text(self.page_index).strip()
        if not text:
            self.statusBar().showMessage("本页没有可复制的文本；扫描件需要 OCR。")
            return
        QApplication.clipboard().setText(text)
        self.statusBar().showMessage(f"已复制第 {self.page_index + 1} 页文本，共 {len(text)} 个字符。")

    def toggle_full_screen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def print_document(self) -> None:
        if self.document is None:
            return
        printer = QPrinter(QPrinter.HighResolution)
        printer.setDocName(self.document.path.name)
        printer.setFromTo(1, self.document.page_count)
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle("打印 PDF")
        if not dialog.exec():
            return
        try:
            self.print_to_printer(printer)
            self.statusBar().showMessage("打印任务已完成。")
        except Exception as exc:
            QMessageBox.critical(self, "打印失败", str(exc))

    def print_to_printer(self, printer: QPrinter) -> None:
        if self.document is None:
            return
        first, last = 0, self.document.page_count - 1
        print_range = printer.printRange()
        if print_range == QPrinter.PrintRange.PageRange:
            first = max(0, printer.fromPage() - 1)
            last = min(last, printer.toPage() - 1)
        elif print_range == QPrinter.PrintRange.CurrentPage:
            first = last = self.page_index
        painter = QPainter()
        if not painter.begin(printer):
            raise RuntimeError("无法初始化打印设备。")
        try:
            for index in range(first, last + 1):
                if index > first and not printer.newPage():
                    raise RuntimeError("打印机无法创建下一页。")
                width, height = self.document.page_size(index)
                target = printer.pageRect(QPrinter.Unit.DevicePixel).toRect()
                scale = max(0.1, min(16.0, target.width() / width, target.height() / height))
                image = self.document.render_page(index, scale)
                scaled = image.size().scaled(target.size(), Qt.KeepAspectRatio)
                origin = QPoint(
                    target.x() + (target.width() - scaled.width()) // 2,
                    target.y() + (target.height() - scaled.height()) // 2,
                )
                painter.drawImage(QRect(origin, scaled), image)
        finally:
            painter.end()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.document is not None and (self.fit_width or self.fit_page):
            QTimer.singleShot(0, self.render_current_page)

    def _focus_search(self) -> None:
        self.search_box.setFocus()
        self.search_box.selectAll()

    def run_search(self) -> None:
        if self.document is None:
            return
        query = self.search_box.text().strip()
        self.search_results.clear()
        if not query:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            hits = self.document.search(query)
            for hit in hits:
                item = QListWidgetItem(f"第 {hit.page_index + 1} 页 · {hit.occurrences} 处\n{hit.snippet}")
                item.setData(Qt.UserRole, hit.page_index)
                self.search_results.addItem(item)
            self.tabs.setTabText(3, f"搜索结果 ({len(hits)})")
            self.tabs.setCurrentWidget(self.search_results)
            self.statusBar().showMessage(f"“{query}”：{len(hits)} 页有匹配")
        finally:
            QApplication.restoreOverrideCursor()

    def _thumbnail_clicked(self, item: QListWidgetItem) -> None:
        self.go_to_page(item.data(Qt.UserRole))

    def _outline_clicked(self, item: QTreeWidgetItem) -> None:
        page_index = item.data(0, Qt.UserRole)
        if isinstance(page_index, int) and page_index >= 0:
            self.go_to_page(page_index)

    def _annotation_clicked(self, item: QTreeWidgetItem) -> None:
        self.go_to_page(item.data(0, Qt.UserRole))

    def _search_hit_clicked(self, item: QListWidgetItem) -> None:
        self.go_to_page(item.data(Qt.UserRole))

    def closeEvent(self, event) -> None:
        if self.document is not None:
            self.document.close()
        super().closeEvent(event)


def main() -> int:
    smoke_test = "--smoke-test" in sys.argv
    smoke_image_test = "--smoke-image-test" in sys.argv
    smoke_tools_test = "--smoke-tools-test" in sys.argv
    paths = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
    app = QApplication(sys.argv)
    app.setApplicationName("PDFLens")
    app.setFont(QFont("Microsoft YaHei UI", 9))
    if smoke_test or smoke_image_test or smoke_tools_test:
        import tempfile

        smoke_settings = QSettings(
            str(Path(tempfile.gettempdir()) / "pdflens-smoke-settings.ini"),
            QSettings.IniFormat,
        )
        smoke_settings.clear()
        window = MainWindow(settings=smoke_settings)
    else:
        window = MainWindow()
    window.show()
    opened = True
    smoke_directory = None
    if smoke_image_test:
        import tempfile

        from PIL import Image

        from image_to_pdf import convert_images_to_pdf

        smoke_directory = tempfile.TemporaryDirectory(prefix="pdflens-smoke-")
        temporary = Path(smoke_directory.name)
        jpeg = temporary / "smoke.jpg"
        png = temporary / "transparent.png"
        Image.new("RGB", (160, 100), "navy").save(jpeg)
        Image.new("RGBA", (100, 160), (255, 0, 0, 0)).save(png)
        try:
            output = convert_images_to_pdf(
                [jpeg, png], temporary / "converted.pdf", page_mode="a4"
            )
            opened = window.open_path(output)
            if opened:
                output = convert_images_to_pdf(
                    [png, jpeg],
                    output,
                    page_mode="a4",
                    overwrite=True,
                    before_replace=window._release_document_for_save,
                )
                opened = window.open_path(output)
        except Exception:
            return 3
    elif smoke_tools_test:
        import tempfile

        from pypdf import PdfReader, PdfWriter

        from pdf_tools import export_pdf_to_images, merge_pdfs, rotate_pages

        smoke_directory = tempfile.TemporaryDirectory(prefix="pdflens-tools-smoke-")
        temporary = Path(smoke_directory.name)
        try:
            for name, count in (("first.pdf", 1), ("second.pdf", 2)):
                writer = PdfWriter()
                for _ in range(count):
                    writer.add_blank_page(width=300, height=400)
                with (temporary / name).open("wb") as stream:
                    writer.write(stream)
                writer.close()
            output = merge_pdfs(
                [temporary / "first.pdf", temporary / "second.pdf"],
                temporary / "merged.pdf",
            )
            opened = window.open_path(output)
            output = rotate_pages(
                output,
                output,
                "1",
                angle=90,
                overwrite=True,
                before_replace=window._release_document_for_save,
            )
            opened = window.open_path(output) and PdfReader(output).pages[0].rotation == 90
            images = export_pdf_to_images(output, temporary, "1-2", "png", scale=0.5)
            printed = temporary / "printed.pdf"
            printer = QPrinter(QPrinter.HighResolution)
            printer.setOutputFormat(QPrinter.PdfFormat)
            printer.setOutputFileName(str(printed))
            window.print_to_printer(printer)
            opened = opened and len(images) == 2 and len(PdfReader(printed).pages) == 3
        except Exception:
            return 4
    elif paths:
        opened = window.open_path(paths[0])
    if smoke_test or smoke_image_test or smoke_tools_test:
        if not opened:
            return 2
        QTimer.singleShot(1800, app.quit)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
