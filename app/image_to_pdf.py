from __future__ import annotations

import os
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path

import img2pdf
from PIL import Image

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
PAGE_MODES = {"original", "a4"}
A4_WIDTH_PT = 210 / 25.4 * 72
A4_HEIGHT_PT = 297 / 25.4 * 72
A4_MARGIN_PT = 10 / 25.4 * 72


class ImagePdfError(Exception):
    """图片无法转换为 PDF 时显示的友好错误。"""


def convert_images_to_pdf(
    image_paths: Iterable[str | Path],
    output_path: str | Path,
    page_mode: str = "original",
    overwrite: bool = False,
    before_replace: Callable[[Path], None] | None = None,
) -> Path:
    """按顺序转换图片；替换输出前可暂时释放占用该文件的阅读器。"""
    paths = [Path(path) for path in image_paths]
    output = Path(output_path)
    if not paths:
        raise ImagePdfError("请至少选择一张图片。")
    if page_mode not in PAGE_MODES:
        raise ImagePdfError(f"不支持的页面模式：{page_mode}")
    if output.suffix.lower() != ".pdf":
        raise ImagePdfError("输出文件必须使用 .pdf 扩展名。")
    if not output.parent.is_dir():
        raise ImagePdfError("输出目录不存在，请重新选择保存位置。")
    if output.exists() and not overwrite:
        raise ImagePdfError("输出文件已存在；如需覆盖，请明确确认。")
    for path in paths:
        if not path.is_file():
            raise ImagePdfError(f"图片不存在：{path}")
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ImagePdfError(f"不支持的图片格式：{path.name}")

    if page_mode == "a4":
        layout_fun = img2pdf.get_layout_fun(
            pagesize=(A4_WIDTH_PT, A4_HEIGHT_PT),
            border=(A4_MARGIN_PT, A4_MARGIN_PT),
        )
    else:
        layout_fun = img2pdf.get_fixed_dpi_layout_fun((96, 96))

    temporary_output: Path | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="pdflens-images-") as temporary_directory:
            prepared = [
                _prepare_image(path, Path(temporary_directory), index)
                for index, path in enumerate(paths)
            ]
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=f"{output.stem}-",
                suffix=".tmp",
                dir=output.parent,
                delete=False,
            ) as stream:
                temporary_output = Path(stream.name)
                img2pdf.convert(
                    [str(path) for path in prepared],
                    layout_fun=layout_fun,
                    rotation=img2pdf.Rotation.ifvalid,
                    outputstream=stream,
                )
        if output.exists() and not overwrite:
            raise ImagePdfError("输出文件已存在；如需覆盖，请明确确认。")
        if before_replace is not None:
            before_replace(output)
        try:
            os.replace(temporary_output, output)
        except PermissionError as exc:
            raise ImagePdfError(
                f"无法保存 PDF：{output}\n"
                "文件仍被其他程序占用，或当前目录没有写入权限。"
                "请关闭占用该 PDF 的程序后重试，或选择其他保存位置。"
            ) from exc
        temporary_output = None
        return output
    except ImagePdfError:
        raise
    except Exception as exc:
        raise ImagePdfError(f"图片转 PDF 失败：{exc}") from exc
    finally:
        if temporary_output is not None:
            temporary_output.unlink(missing_ok=True)


def _prepare_image(path: Path, temporary_directory: Path, index: int) -> Path:
    """PDF 不支持通用 alpha 通道，透明图片先合成到白色背景。"""
    if path.suffix.lower() in {".jpg", ".jpeg"}:
        return path
    with Image.open(path) as image:
        image.seek(0)
        has_transparency = image.mode in {"RGBA", "LA"} or "transparency" in image.info
        if not has_transparency:
            return path
        rgba = image.convert("RGBA")
        flattened = Image.new("RGB", rgba.size, "white")
        flattened.paste(rgba, mask=rgba.getchannel("A"))
        prepared = temporary_directory / f"flattened-{index}.png"
        flattened.save(prepared, format="PNG")
        return prepared
