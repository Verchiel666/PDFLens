from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from image_to_pdf import ImagePdfError, SUPPORTED_EXTENSIONS, convert_images_to_pdf

IMAGE_FILE_FILTER = "图片文件 (*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp)"


class ImageToPdfDialog(QDialog):
    def __init__(self, parent=None, before_save: Callable[[Path], None] | None = None):
        super().__init__(parent)
        self.result_path: Path | None = None
        self._before_save = before_save
        self.setWindowTitle("图片转 PDF")
        self.resize(760, 540)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("按列表顺序合并图片，每张图片生成一页；可拖动列表项排序。"))
        self.image_list = QListWidget()
        self.image_list.setSelectionMode(QListWidget.ExtendedSelection)
        self.image_list.setDragDropMode(QListWidget.InternalMove)
        self.image_list.setDefaultDropAction(Qt.MoveAction)
        layout.addWidget(self.image_list, stretch=1)

        list_buttons = QHBoxLayout()
        for text, callback in (
            ("添加图片", self.add_images),
            ("移除选中", self.remove_selected),
            ("上移", lambda: self.move_selected(-1)),
            ("下移", lambda: self.move_selected(1)),
            ("清空", self.image_list.clear),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            list_buttons.addWidget(button)
        layout.addLayout(list_buttons)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("页面设置："))
        self.page_mode_combo = QComboBox()
        self.page_mode_combo.addItem("原始尺寸（96 DPI）", "original")
        self.page_mode_combo.addItem("A4 适应页面（10 mm 边距，保持比例居中）", "a4")
        mode_row.addWidget(self.page_mode_combo, stretch=1)
        layout.addLayout(mode_row)

        output_row = QHBoxLayout()
        output_row.addWidget(QLabel("输出 PDF："))
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("选择转换后的 PDF 保存位置")
        output_row.addWidget(self.output_edit, stretch=1)
        browse_button = QPushButton("浏览…")
        browse_button.clicked.connect(self.browse_output)
        output_row.addWidget(browse_button)
        layout.addLayout(output_row)

        action_row = QHBoxLayout()
        action_row.addStretch(1)
        cancel_button = QPushButton("取消")
        cancel_button.clicked.connect(self.reject)
        action_row.addWidget(cancel_button)
        self.convert_button = QPushButton("开始转换")
        self.convert_button.setDefault(True)
        self.convert_button.clicked.connect(self.convert)
        action_row.addWidget(self.convert_button)
        layout.addLayout(action_row)

    def add_images(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择要转换的图片", "", IMAGE_FILE_FILTER)
        if paths:
            self.add_image_paths(paths)

    def add_image_paths(self, paths) -> None:
        for value in paths:
            path = Path(value)
            if path.suffix.lower() not in SUPPORTED_EXTENSIONS or not path.is_file():
                continue
            item = QListWidgetItem(str(path))
            item.setData(Qt.UserRole, str(path))
            item.setToolTip(str(path))
            self.image_list.addItem(item)
        if self.image_list.count() and not self.output_edit.text().strip():
            first = self.image_paths()[0]
            self.output_edit.setText(str(first.parent / f"{first.stem}-合并.pdf"))

    def image_paths(self) -> list[Path]:
        return [
            Path(self.image_list.item(index).data(Qt.UserRole))
            for index in range(self.image_list.count())
        ]

    def remove_selected(self) -> None:
        for row in sorted((index.row() for index in self.image_list.selectedIndexes()), reverse=True):
            self.image_list.takeItem(row)

    def move_selected(self, direction: int) -> None:
        row = self.image_list.currentRow()
        target = row + direction
        if row < 0 or not 0 <= target < self.image_list.count():
            return
        item = self.image_list.takeItem(row)
        self.image_list.insertItem(target, item)
        self.image_list.setCurrentRow(target)

    def browse_output(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "保存 PDF",
            self.output_edit.text(),
            "PDF 文件 (*.pdf)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if path:
            self.output_edit.setText(path)

    def convert(self) -> None:
        paths = self.image_paths()
        if not paths:
            QMessageBox.warning(self, "没有图片", "请先添加至少一张图片。")
            return
        output_text = self.output_edit.text().strip()
        if not output_text:
            QMessageBox.warning(self, "没有输出路径", "请选择转换后的 PDF 保存位置。")
            return
        output = Path(output_text)
        if not output.suffix:
            output = output.with_suffix(".pdf")
            self.output_edit.setText(str(output))
        overwrite = False
        if output.exists():
            answer = QMessageBox.question(
                self,
                "确认覆盖",
                f"输出文件已存在：\n{output}\n\n确定要替换它吗？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
            overwrite = True
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.convert_button.setEnabled(False)
        try:
            self.result_path = convert_images_to_pdf(
                paths,
                output,
                page_mode=self.page_mode_combo.currentData(),
                overwrite=overwrite,
                before_replace=self._before_save,
            )
        except (ImagePdfError, OSError) as exc:
            QMessageBox.critical(self, "转换失败", str(exc))
            return
        finally:
            self.convert_button.setEnabled(True)
            QApplication.restoreOverrideCursor()
        self.accept()
