from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader

from image_to_pdf import (
    A4_HEIGHT_PT,
    A4_WIDTH_PT,
    ImagePdfError,
    convert_images_to_pdf,
)


def make_image(path: Path, size=(120, 80), color=(220, 30, 40), mode="RGB") -> Path:
    image = Image.new(mode, size, color)
    image.save(path)
    return path


def test_supported_formats_merge_in_selected_order(tmp_path):
    paths = []
    specifications = [
        ("one.jpg", (120, 80)),
        ("two.png", (80, 120)),
        ("three.bmp", (60, 40)),
        ("four.tiff", (40, 60)),
        ("five.webp", (100, 50)),
    ]
    for name, size in specifications:
        paths.append(make_image(tmp_path / name, size=size))

    output = convert_images_to_pdf(paths, tmp_path / "merged.pdf")
    reader = PdfReader(output)
    assert len(reader.pages) == len(paths)
    for page, (_, (width, height)) in zip(reader.pages, specifications):
        assert float(page.mediabox.width) == pytest.approx(width * 72 / 96)
        assert float(page.mediabox.height) == pytest.approx(height * 72 / 96)


def test_jpeg_is_embedded_without_reencoding(tmp_path):
    source = make_image(tmp_path / "original.jpg")
    output = convert_images_to_pdf([source], tmp_path / "lossless.pdf")
    page = PdfReader(output).pages[0]
    xobjects = page["/Resources"]["/XObject"].get_object()
    image = next(iter(xobjects.values())).get_object()
    assert image["/Filter"] == "/DCTDecode"
    assert image._data == source.read_bytes()


def test_a4_mode_fits_and_centers_image(tmp_path):
    source = make_image(tmp_path / "wide.png", size=(1600, 800))
    output = convert_images_to_pdf([source], tmp_path / "a4.pdf", page_mode="a4")
    page = PdfReader(output).pages[0]
    assert float(page.mediabox.width) == pytest.approx(A4_WIDTH_PT)
    assert float(page.mediabox.height) == pytest.approx(A4_HEIGHT_PT)
    content = page.get_contents().get_data()
    assert b" cm" in content


def test_transparent_png_is_flattened_to_white(tmp_path):
    source = make_image(
        tmp_path / "transparent.png",
        color=(255, 0, 0, 0),
        mode="RGBA",
    )
    output = convert_images_to_pdf([source], tmp_path / "transparent.pdf")
    page = PdfReader(output).pages[0]
    xobjects = page["/Resources"]["/XObject"].get_object()
    image = next(iter(xobjects.values())).get_object()
    assert image["/ColorSpace"] == "/DeviceRGB"


def test_existing_output_is_not_overwritten_without_confirmation(tmp_path):
    source = make_image(tmp_path / "source.png")
    output = tmp_path / "existing.pdf"
    output.write_bytes(b"do not replace")
    with pytest.raises(ImagePdfError, match="已存在"):
        convert_images_to_pdf([source], output)
    assert output.read_bytes() == b"do not replace"


def test_invalid_input_and_empty_selection_have_friendly_errors(tmp_path):
    with pytest.raises(ImagePdfError, match="至少选择"):
        convert_images_to_pdf([], tmp_path / "empty.pdf")
    unsupported = tmp_path / "notes.txt"
    unsupported.write_text("not an image", encoding="utf-8")
    with pytest.raises(ImagePdfError, match="不支持"):
        convert_images_to_pdf([unsupported], tmp_path / "invalid.pdf")
