from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Callable, Iterable
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter

from pdf_document import PdfDocument

BeforeReplace = Callable[[Path], None]


class PdfToolsError(Exception):
    """PDF 工具操作失败时显示的友好错误。"""


def parse_page_range(specification: str, page_count: int) -> list[int]:
    """把 1-3,5 形式的页码转为不重复的零基索引，并保留指定顺序。"""
    if page_count < 1:
        raise PdfToolsError("PDF 没有可处理的页面。")
    if not specification.strip():
        return list(range(page_count))
    result: list[int] = []
    for part in specification.split(","):
        match = re.fullmatch(r"\s*(\d+)(?:\s*-\s*(\d+))?\s*", part)
        if not match:
            raise PdfToolsError(f"页码格式不正确：{part.strip() or '（空）'}；示例：1-3,5")
        first = int(match.group(1))
        last = int(match.group(2) or first)
        if first < 1 or last < first or last > page_count:
            raise PdfToolsError(f"页码超出范围：{part.strip()}；本文档共 {page_count} 页。")
        for page_number in range(first, last + 1):
            index = page_number - 1
            if index not in result:
                result.append(index)
    if not result:
        raise PdfToolsError("没有可处理的页面。")
    return result


def merge_pdfs(
    input_paths: Iterable[str | Path],
    output_path: str | Path,
    overwrite: bool = False,
    before_replace: BeforeReplace | None = None,
) -> Path:
    paths = [Path(path) for path in input_paths]
    if len(paths) < 2:
        raise PdfToolsError("合并 PDF 至少需要两个文件。")
    output = Path(output_path)
    writer = PdfWriter()
    try:
        for index, path in enumerate(paths, start=1):
            _validate_pdf_path(path)
            reader = _reader(path)
            if reader.get_fields():
                reader.add_form_topname(f"document{index}")
            writer.append(reader)
        writer.add_metadata({"/Producer": "PDFLens", "/Title": output.stem})
        return _write_pdf(writer, output, overwrite, before_replace)
    except PdfToolsError:
        raise
    except Exception as exc:
        raise PdfToolsError(f"合并 PDF 失败：{exc}") from exc


def extract_pages(
    input_path: str | Path,
    output_path: str | Path,
    page_range: str = "",
    overwrite: bool = False,
    before_replace: BeforeReplace | None = None,
) -> Path:
    source = Path(input_path)
    _validate_pdf_path(source)
    try:
        reader = _reader(source)
        selected = parse_page_range(page_range, len(reader.pages))
        writer = PdfWriter()
        for index in selected:
            writer.add_page(reader.pages[index])
        writer.add_metadata({"/Producer": "PDFLens", "/Title": Path(output_path).stem})
        return _write_pdf(writer, Path(output_path), overwrite, before_replace)
    except PdfToolsError:
        raise
    except Exception as exc:
        raise PdfToolsError(f"提取页面失败：{exc}") from exc


def delete_pages(
    input_path: str | Path,
    output_path: str | Path,
    page_range: str,
    overwrite: bool = False,
    before_replace: BeforeReplace | None = None,
) -> Path:
    if not page_range.strip():
        raise PdfToolsError("删除页面时必须填写页码范围。")
    source = Path(input_path)
    _validate_pdf_path(source)
    try:
        reader = _reader(source)
        removed = set(parse_page_range(page_range, len(reader.pages)))
        retained = [index for index in range(len(reader.pages)) if index not in removed]
        if not retained:
            raise PdfToolsError("不能删除文档的全部页面。")
        writer = PdfWriter()
        for index in retained:
            writer.add_page(reader.pages[index])
        writer.add_metadata({"/Producer": "PDFLens", "/Title": Path(output_path).stem})
        return _write_pdf(writer, Path(output_path), overwrite, before_replace)
    except PdfToolsError:
        raise
    except Exception as exc:
        raise PdfToolsError(f"删除页面失败：{exc}") from exc


def rotate_pages(
    input_path: str | Path,
    output_path: str | Path,
    page_range: str = "",
    angle: int = 90,
    overwrite: bool = False,
    before_replace: BeforeReplace | None = None,
) -> Path:
    if angle not in {0, 90, 180, 270}:
        raise PdfToolsError("旋转角度只能是 0、90、180 或 270 度。")
    source = Path(input_path)
    _validate_pdf_path(source)
    try:
        reader = _reader(source)
        selected = set(parse_page_range(page_range, len(reader.pages)))
        writer = PdfWriter()
        writer.append(reader)
        for index in selected:
            writer.pages[index].rotate(angle)
        writer.add_metadata({"/Producer": "PDFLens"})
        return _write_pdf(writer, Path(output_path), overwrite, before_replace)
    except PdfToolsError:
        raise
    except Exception as exc:
        raise PdfToolsError(f"旋转页面失败：{exc}") from exc


def export_pdf_to_images(
    input_path: str | Path,
    output_directory: str | Path,
    page_range: str = "",
    image_format: str = "png",
    scale: float = 2.0,
) -> list[Path]:
    source = Path(input_path)
    _validate_pdf_path(source)
    directory = Path(output_directory)
    extension = image_format.lower().lstrip(".")
    if extension == "jpeg":
        extension = "jpg"
    if extension not in {"png", "jpg"}:
        raise PdfToolsError("导出格式只能是 PNG 或 JPG。")
    if not directory.is_dir():
        raise PdfToolsError("图片输出目录不存在，请重新选择。")
    if not 0.5 <= scale <= 4.0:
        raise PdfToolsError("导出倍率必须在 0.5 到 4.0 之间。")
    document = None
    moved: list[Path] = []
    try:
        document = PdfDocument(source)
        selected = parse_page_range(page_range, document.page_count)
        destinations = [
            directory / f"{source.stem}-第{index + 1:03d}页.{extension}" for index in selected
        ]
        existing = [path.name for path in destinations if path.exists()]
        if existing:
            raise PdfToolsError(f"输出图片已存在，请更换目录或移走旧文件：{existing[0]}")
        with tempfile.TemporaryDirectory(prefix=".pdflens-export-", dir=directory) as temporary:
            temporary_directory = Path(temporary)
            staged: list[tuple[Path, Path]] = []
            for index, destination in zip(selected, destinations):
                image = document.render_page(index, scale)
                temporary_path = temporary_directory / destination.name
                saved = (
                    image.save(str(temporary_path), "PNG")
                    if extension == "png"
                    else image.save(str(temporary_path), "JPEG", quality=95)
                )
                if not saved:
                    raise PdfToolsError(f"无法写入图片：{destination.name}")
                staged.append((temporary_path, destination))
            for temporary_path, destination in staged:
                if destination.exists():
                    raise PdfToolsError(f"输出图片已存在，未覆盖：{destination.name}")
                os.replace(temporary_path, destination)
                moved.append(destination)
        return moved
    except PdfToolsError:
        for path in moved:
            path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        for path in moved:
            path.unlink(missing_ok=True)
        raise PdfToolsError(f"PDF 导出图片失败：{exc}") from exc
    finally:
        if document is not None:
            document.close()


def _validate_pdf_path(path: Path) -> None:
    if path.suffix.lower() != ".pdf" or not path.is_file():
        raise PdfToolsError(f"PDF 文件不存在或扩展名不正确：{path}")


def _reader(path: Path) -> PdfReader:
    # 读入内存后再克隆页面，避免同文件读写时 pypdf 持有源文件句柄。
    reader = PdfReader(BytesIO(path.read_bytes()), strict=False)
    if reader.is_encrypted:
        raise PdfToolsError(f"加密 PDF 不在工具功能范围内，未尝试绕过保护：{path.name}")
    return reader


def _write_pdf(
    writer: PdfWriter,
    output: Path,
    overwrite: bool,
    before_replace: BeforeReplace | None,
) -> Path:
    if output.suffix.lower() != ".pdf":
        raise PdfToolsError("输出文件必须使用 .pdf 扩展名。")
    if not output.parent.is_dir():
        raise PdfToolsError("输出目录不存在，请重新选择保存位置。")
    if output.exists() and not overwrite:
        raise PdfToolsError("输出文件已存在；如需覆盖，请明确确认。")
    temporary_output: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f"{output.stem}-",
            suffix=".tmp",
            dir=output.parent,
            delete=False,
        ) as stream:
            temporary_output = Path(stream.name)
            writer.write(stream)
        writer.close()
        if output.exists() and not overwrite:
            raise PdfToolsError("输出文件已存在；如需覆盖，请明确确认。")
        if before_replace is not None:
            before_replace(output)
        try:
            os.replace(temporary_output, output)
        except PermissionError as exc:
            raise PdfToolsError(
                f"无法保存 PDF：{output}\n文件可能被其他程序占用，或目录没有写入权限。"
            ) from exc
        temporary_output = None
        return output
    finally:
        if temporary_output is not None:
            temporary_output.unlink(missing_ok=True)
