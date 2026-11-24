from pathlib import Path

import pytest

from pdf_document import EncryptedPdfError, PdfDocument, PdfDocumentError
from pypdf import PdfWriter
from tests.make_sample import create_sample


@pytest.fixture(scope="session")
def sample_pdf(tmp_path_factory) -> Path:
    return create_sample(tmp_path_factory.mktemp("fixtures") / "sample.pdf")


def test_open_metadata_and_page_count(sample_pdf):
    with closing_document(sample_pdf) as document:
        assert document.page_count == 3
        assert document.metadata["Title"] == "PDFLens interoperability fixture"
        assert document.page_size(0)[0] > 500


def test_render_changes_dimensions_with_scale(sample_pdf):
    with closing_document(sample_pdf) as document:
        normal = document.render_page(0, 1.0)
        enlarged = document.render_page(0, 2.0)
        assert not normal.isNull()
        assert abs(enlarged.width() - normal.width() * 2) <= 1
        assert abs(enlarged.height() - normal.height() * 2) <= 1


def test_search_counts_case_insensitive_hits(sample_pdf):
    with closing_document(sample_pdf) as document:
        hits = document.search("needle")
        assert len(hits) == 1
        assert hits[0].page_index == 1
        assert hits[0].occurrences == 2
        assert "needle" in hits[0].snippet.lower()


def test_outline_annotations_and_form_field(sample_pdf):
    with closing_document(sample_pdf) as document:
        outline = document.outline()
        assert len(outline) == 3
        assert outline[0].title.startswith("Chapter 1")
        assert outline[2].page_index == 2
        annotations = document.annotations()
        assert {item.subtype for item in annotations} >= {"Text", "Widget"}
        widget = next(item for item in annotations if item.subtype == "Widget")
        assert widget.field_type == "Tx"
        assert widget.value == "Example customer"


def test_encrypted_pdf_is_rejected_without_bypass(tmp_path):
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("secret")
    encrypted = tmp_path / "encrypted.pdf"
    with encrypted.open("wb") as stream:
        writer.write(stream)
    with pytest.raises(EncryptedPdfError):
        PdfDocument(encrypted)


def test_invalid_pdf_has_friendly_error(tmp_path):
    invalid = tmp_path / "invalid.pdf"
    invalid.write_bytes(b"not a pdf")
    with pytest.raises(PdfDocumentError, match="无法打开 PDF"):
        PdfDocument(invalid)


class closing_document:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        self.document = PdfDocument(self.path)
        return self.document

    def __exit__(self, *_):
        self.document.close()
