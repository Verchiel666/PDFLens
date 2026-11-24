from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pdf_tools import (
    PdfToolsError,
    delete_pages,
    export_pdf_to_images,
    extract_pages,
    merge_pdfs,
    rotate_pages,
)

PDF_FILTER = "PDF 文件 (*.pdf)"


class PdfToolsDialog(QDialog):
    def __init__(
        self,
        parent=None,
        current_pdf: str | Path | None = None,
        before_save: Callable[[Path], None] | None = None,
    ):
        super().__init__(parent)
        self._before_save = before_save
        self.result_pdf: Path | None = None
        self.result_images: list[Path] = []
        self.setWindowTitle("PDF 工具")
        self.resize(780, 560)
        self.tabs = QTabWidget()
        self._build_merge_tab()
        self._build_pages_tab()
        self._build_export_tab()
        if current_pdf:
            self.set_current_pdf(Path(current_pdf))
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_button = QPushButton("关闭")
        cancel_button.clicked.connect(self.reject)
        buttons.addWidget(cancel_button)
        self.run_button = QPushButton("开始执行")
        self.run_button.setDefault(True)
        self.run_button.clicked.connect(self.run_current)
        buttons.addWidget(self.run_button)
        layout.addLayout(buttons)

    def _build_merge_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addWidget(QLabel("按列表顺序合并两个或更多 PDF；可拖动列表项排序。"))
        self.merge_list = QListWidget()
        self.merge_list.setDragDropMode(QListWidget.InternalMove)
        self.merge_list.setDefaultDropAction(Qt.MoveAction)
        self.merge_list.setSelectionMode(QListWidget.ExtendedSelection)
        layout.addWidget(self.merge_list, stretch=1)
        row = QHBoxLayout()
        for text, callback in (
            ("添加 PDF", self.add_merge_files),
            ("移除选中", self.remove_merge_files),
            ("上移", lambda: self.move_merge_file(-1)),
            ("下移", lambda: self.move_merge_file(1)),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        self.merge_output = QLineEdit()
        layout.addLayout(self._output_row("输出 PDF：", self.merge_output, self.browse_merge_output))
        self.tabs.addTab(tab, "合并 PDF")

    def _build_pages_tab(self) -> None:
        tab = QWidget()
        form = QFormLayout(tab)
        self.pages_input = QLineEdit()
        form.addRow("输入 PDF：", self._browse_row(self.pages_input, self.browse_pages_input))
        self.page_operation = QComboBox()
        self.page_operation.addItem("提取指定页（按填写顺序）", "extract")
        self.page_operation.addItem("删除指定页", "delete")
        self.page_operation.addItem("旋转指定页", "rotate")
        self.page_operation.currentIndexChanged.connect(self._operation_changed)
        form.addRow("操作：", self.page_operation)
        self.pages_range = QLineEdit()
        self.pages_range.setPlaceholderText("示例：1-3,5；提取/旋转留空表示全部")
        form.addRow("页码范围：", self.pages_range)
        self.rotate_angle = QComboBox()
        for angle in (90, 180, 270):
            self.rotate_angle.addItem(f"{angle}°（顺时针）", angle)
        self.rotate_angle.setEnabled(False)
        form.addRow("旋转角度：", self.rotate_angle)
        self.pages_output = QLineEdit()
        form.addRow("输出 PDF：", self._browse_row(self.pages_output, self.browse_pages_output))
        self.tabs.addTab(tab, "提取 / 删除 / 旋转")

    def _build_export_tab(self) -> None:
        tab = QWidget()
        form = QFormLayout(tab)
        self.export_input = QLineEdit()
        form.addRow("输入 PDF：", self._browse_row(self.export_input, self.browse_export_input))
        self.export_range = QLineEdit()
        self.export_range.setPlaceholderText("示例：1-3,5；留空表示全部页面")
        form.addRow("页码范围：", self.export_range)
        self.export_format = QComboBox()
        self.export_format.addItem("PNG（清晰、无损）", "png")
        self.export_format.addItem("JPG（较小、质量 95）", "jpg")
        form.addRow("图片格式：", self.export_format)
        self.export_scale = QDoubleSpinBox()
        self.export_scale.setRange(0.5, 4.0)
        self.export_scale.setSingleStep(0.5)
        self.export_scale.setValue(2.0)
        self.export_scale.setSuffix(" ×")
        form.addRow("导出倍率：", self.export_scale)
        self.export_output = QLineEdit()
        form.addRow("输出目录：", self._browse_row(self.export_output, self.browse_export_output))
        self.tabs.addTab(tab, "PDF 转图片")

    def _browse_row(self, line_edit: QLineEdit, callback) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(line_edit, stretch=1)
        button = QPushButton("浏览…")
        button.clicked.connect(callback)
        row.addWidget(button)
        return row

    def _output_row(self, label: str, line_edit: QLineEdit, callback) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        row.addWidget(line_edit, stretch=1)
        button = QPushButton("浏览…")
        button.clicked.connect(callback)
        row.addWidget(button)
        return row

    def set_current_pdf(self, path: Path) -> None:
        self.pages_input.setText(str(path))
        self.export_input.setText(str(path))
        self.pages_output.setText(str(path.parent / f"{path.stem}-页面处理.pdf"))
        self.export_output.setText(str(path.parent))

    def add_merge_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择要合并的 PDF", "", PDF_FILTER)
        self.add_merge_paths(paths)

    def add_merge_paths(self, paths) -> None:
        for value in paths:
            path = Path(value)
            if path.suffix.lower() == ".pdf" and path.is_file():
                item = QListWidgetItem(str(path))
                item.setData(Qt.UserRole, str(path))
                self.merge_list.addItem(item)
        if self.merge_list.count() and not self.merge_output.text().strip():
            first = self.merge_paths()[0]
            self.merge_output.setText(str(first.parent / f"{first.stem}-合并.pdf"))

    def merge_paths(self) -> list[Path]:
        return [
            Path(self.merge_list.item(index).data(Qt.UserRole))
            for index in range(self.merge_list.count())
        ]

    def remove_merge_files(self) -> None:
        for row in sorted((index.row() for index in self.merge_list.selectedIndexes()), reverse=True):
            self.merge_list.takeItem(row)

    def move_merge_file(self, direction: int) -> None:
        row = self.merge_list.currentRow()
        target = row + direction
        if row < 0 or not 0 <= target < self.merge_list.count():
            return
        item = self.merge_list.takeItem(row)
        self.merge_list.insertItem(target, item)
        self.merge_list.setCurrentRow(target)

    def browse_merge_output(self) -> None:
        self._browse_pdf_save(self.merge_output)

    def browse_pages_input(self) -> None:
        self._browse_pdf_input(self.pages_input)

    def browse_export_input(self) -> None:
        self._browse_pdf_input(self.export_input)

    def browse_pages_output(self) -> None:
        self._browse_pdf_save(self.pages_output)

    def browse_export_output(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择图片输出目录", self.export_output.text())
        if path:
            self.export_output.setText(path)

    def _browse_pdf_input(self, line_edit: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择 PDF", line_edit.text(), PDF_FILTER)
        if path:
            line_edit.setText(path)

    def _browse_pdf_save(self, line_edit: QLineEdit) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "保存 PDF",
            line_edit.text(),
            PDF_FILTER,
            options=QFileDialog.DontConfirmOverwrite,
        )
        if path:
            line_edit.setText(path)

    def _operation_changed(self) -> None:
        self.rotate_angle.setEnabled(self.page_operation.currentData() == "rotate")

    def run_current(self) -> None:
        try:
            if self.tabs.currentIndex() == 0:
                self._run_merge()
            elif self.tabs.currentIndex() == 1:
                self._run_pages()
            else:
                self._run_export()
        except (PdfToolsError, OSError) as exc:
            QMessageBox.critical(self, "操作失败", str(exc))

    def _run_merge(self) -> None:
        output = self._confirmed_output(self.merge_output)
        if output is None:
            return
        self.result_pdf = merge_pdfs(
            self.merge_paths(), output, overwrite=output.exists(), before_replace=self._before_save
        )
        self.accept()

    def _run_pages(self) -> None:
        source = Path(self.pages_input.text().strip())
        output = self._confirmed_output(self.pages_output)
        if output is None:
            return
        operation = self.page_operation.currentData()
        arguments = dict(
            output_path=output,
            page_range=self.pages_range.text(),
            overwrite=output.exists(),
            before_replace=self._before_save,
        )
        if operation == "extract":
            self.result_pdf = extract_pages(source, **arguments)
        elif operation == "delete":
            self.result_pdf = delete_pages(source, **arguments)
        else:
            self.result_pdf = rotate_pages(
                source, **arguments, angle=self.rotate_angle.currentData()
            )
        self.accept()

    def _run_export(self) -> None:
        self.result_images = export_pdf_to_images(
            self.export_input.text().strip(),
            self.export_output.text().strip(),
            page_range=self.export_range.text(),
            image_format=self.export_format.currentData(),
            scale=self.export_scale.value(),
        )
        QMessageBox.information(
            self,
            "导出完成",
            f"已导出 {len(self.result_images)} 张图片到：\n{self.export_output.text()}",
        )

    def _confirmed_output(self, line_edit: QLineEdit) -> Path | None:
        text = line_edit.text().strip()
        if not text:
            raise PdfToolsError("请选择输出 PDF 保存位置。")
        output = Path(text)
        if not output.suffix:
            output = output.with_suffix(".pdf")
            line_edit.setText(str(output))
        if output.exists():
            answer = QMessageBox.question(
                self,
                "确认覆盖",
                f"输出文件已存在：\n{output}\n\n确定要替换它吗？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return None
        return output
