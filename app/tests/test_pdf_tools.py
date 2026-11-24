from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from pdf_document import PdfDocument
from pdf_tools import (
    PdfToolsError,
    delete_pages,
    export_pdf_to_images,
    extract_pages,
    merge_pdfs,
    parse_page_range,
    rotate_pages,
)


def make_pdf(path: Path, page_count: int) -> Path:
    writer = PdfWriter()
    for index in range(page_count):
        writer.add_blank_page(width=300 + index * 10, height=400 + index * 10)
    with path.open("wb") as stream:
        writer.write(stream)
    writer.close()
    return path


def test_page_range_supports_order_ranges_and_deduplication():
    assert parse_page_range("3,1-2,3", 4) == [2, 0, 1]
    assert parse_page_range("", 3) == [0, 1, 2]
    with pytest.raises(PdfToolsError, match="超出范围"):
        parse_page_range("0-2", 3)
    with pytest.raises(PdfToolsError, match="格式"):
        parse_page_range("1;3", 3)


def test_merge_and_extract_preserve_requested_page_order(tmp_path):
    first = make_pdf(tmp_path / "first.pdf", 2)
    second = make_pdf(tmp_path / "second.pdf", 3)
    merged = merge_pdfs([first, second], tmp_path / "merged.pdf")
    assert len(PdfReader(merged).pages) == 5

    extracted = extract_pages(merged, tmp_path / "extracted.pdf", "5,1-2")
    pages = PdfReader(extracted).pages
    assert len(pages) == 3
    assert float(pages[0].mediabox.width) == 320
    assert float(pages[1].mediabox.width) == 300
    assert float(pages[2].mediabox.width) == 310


def test_delete_and_rotate_only_selected_pages(tmp_path):
    source = make_pdf(tmp_path / "source.pdf", 4)
    deleted = delete_pages(source, tmp_path / "deleted.pdf", "2,4")
    reader = PdfReader(deleted)
    assert len(reader.pages) == 2
    assert [float(page.mediabox.width) for page in reader.pages] == [300, 320]

    rotated = rotate_pages(source, tmp_path / "rotated.pdf", "2-3", angle=90)
    reader = PdfReader(rotated)
    assert [page.rotation for page in reader.pages] == [0, 90, 90, 0]


def test_delete_all_pages_is_rejected(tmp_path):
    source = make_pdf(tmp_path / "source.pdf", 2)
    with pytest.raises(PdfToolsError, match="全部页面"):
        delete_pages(source, tmp_path / "empty.pdf", "1-2")


def test_export_pdf_to_png_and_jpeg_without_overwrite(tmp_path):
    source = make_pdf(tmp_path / "source.pdf", 3)
    output_directory = tmp_path / "images"
    output_directory.mkdir()
    outputs = export_pdf_to_images(source, output_directory, "1,3", "png", scale=1.0)
    assert len(outputs) == 2
    assert [path.suffix for path in outputs] == [".png", ".png"]
    with Image.open(outputs[0]) as image:
        assert image.size == (300, 400)

    jpg_outputs = export_pdf_to_images(source, output_directory, "2", "jpg", scale=0.5)
    assert jpg_outputs[0].suffix == ".jpg"
    with Image.open(jpg_outputs[0]) as image:
        assert image.size == (155, 205)
    with pytest.raises(PdfToolsError, match="已存在"):
        export_pdf_to_images(source, output_directory, "1", "png")


def test_page_tool_can_replace_pdf_released_by_reader(tmp_path):
    output = make_pdf(tmp_path / "open.pdf", 2)
    document = PdfDocument(output)
    released = []

    def release(path):
        released.append(path)
        document.close()

    rotate_pages(
        output,
        output,
        "1",
        angle=90,
        overwrite=True,
        before_replace=release,
    )
    assert released == [output]
    assert PdfReader(output).pages[0].rotation == 90


def test_merge_requires_two_inputs_and_refuses_accidental_overwrite(tmp_path):
    source = make_pdf(tmp_path / "source.pdf", 1)
    with pytest.raises(PdfToolsError, match="至少.*两个"):
        merge_pdfs([source], tmp_path / "out.pdf")
    with pytest.raises(PdfToolsError, match="已存在"):
        extract_pages(source, source, "1")
