from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

import pypdfium2 as pdfium
from pypdf import PdfReader
from PySide6.QtGui import QImage


class PdfDocumentError(RuntimeError):
    pass


class EncryptedPdfError(PdfDocumentError):
    pass


@dataclass(slots=True)
class OutlineItem:
    title: str
    page_index: int
    children: list["OutlineItem"] = field(default_factory=list)


@dataclass(slots=True)
class AnnotationInfo:
    page_index: int
    subtype: str
    contents: str
    title: str = ""
    field_type: str = ""
    value: str = ""
    rect: tuple[float, ...] = ()


@dataclass(slots=True)
class SearchHit:
    page_index: int
    occurrences: int
    snippet: str


class PdfDocument:
    """Read-only PDF model. PDFium renders; pypdf reads document objects."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._stream: BinaryIO | None = None
        self._reader: PdfReader | None = None
        self._pdf: pdfium.PdfDocument | None = None
        try:
            self._stream = self.path.open("rb")
            self._reader = PdfReader(self._stream, strict=False)
            if self._reader.is_encrypted:
                raise EncryptedPdfError("加密 PDF 不在本 MVP 范围内；不会尝试绕过文档保护。")
            self._pdf = pdfium.PdfDocument(str(self.path))
            if len(self._pdf) != len(self._reader.pages):
                raise PdfDocumentError("PDF 引擎对页数的解析不一致，文档可能已损坏。")
        except EncryptedPdfError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise PdfDocumentError(f"无法打开 PDF：{exc}") from exc

    @property
    def page_count(self) -> int:
        return len(self._pdf) if self._pdf is not None else 0

    @property
    def metadata(self) -> dict[str, str]:
        if self._reader is None:
            return {}
        return {
            str(key).lstrip("/"): str(value)
            for key, value in (self._reader.metadata or {}).items()
            if value is not None
        }

    def page_size(self, page_index: int) -> tuple[float, float]:
        self._check_page(page_index)
        page = self._pdf[page_index]
        try:
            return tuple(float(value) for value in page.get_size())
        finally:
            page.close()

    def render_page(self, page_index: int, scale: float = 1.0) -> QImage:
        self._check_page(page_index)
        if not 0.05 <= scale <= 16:
            raise ValueError("scale must be between 0.05 and 16")
        page = self._pdf[page_index]
        try:
            bitmap = page.render(
                scale=scale,
                rev_byteorder=True,
                prefer_bgrx=True,
                draw_annots=True,
            )
            try:
                image = QImage(
                    bitmap.buffer,
                    bitmap.width,
                    bitmap.height,
                    bitmap.stride,
                    QImage.Format_RGBX8888,
                )
                return image.copy()
            finally:
                bitmap.close()
        finally:
            page.close()

    def page_text(self, page_index: int) -> str:
        self._check_page(page_index)
        page = self._pdf[page_index]
        try:
            text_page = page.get_textpage()
            try:
                return text_page.get_text_range()
            finally:
                text_page.close()
        finally:
            page.close()

    def search(self, query: str) -> list[SearchHit]:
        query = query.strip()
        if not query:
            return []
        pattern = re.compile(re.escape(query), re.IGNORECASE)
        hits: list[SearchHit] = []
        for page_index in range(self.page_count):
            text = self.page_text(page_index)
            matches = list(pattern.finditer(text))
            if not matches:
                continue
            first = matches[0]
            start = max(0, first.start() - 60)
            end = min(len(text), first.end() + 100)
            snippet = re.sub(r"\s+", " ", text[start:end]).strip()
            hits.append(SearchHit(page_index, len(matches), snippet))
        return hits

    def outline(self) -> list[OutlineItem]:
        if self._reader is None:
            return []

        def walk(nodes) -> list[OutlineItem]:
            result: list[OutlineItem] = []
            for node in nodes:
                if isinstance(node, list):
                    children = walk(node)
                    if result:
                        result[-1].children.extend(children)
                    else:
                        result.extend(children)
                    continue
                try:
                    page_index = self._reader.get_destination_page_number(node)
                except Exception:
                    page_index = -1
                title = str(getattr(node, "title", "") or "未命名目录项")
                result.append(OutlineItem(title, page_index))
            return result

        try:
            return walk(self._reader.outline)
        except Exception:
            return []

    def annotations(self) -> list[AnnotationInfo]:
        if self._reader is None:
            return []
        result: list[AnnotationInfo] = []
        for page_index, page in enumerate(self._reader.pages):
            try:
                references = page.get("/Annots", []) or []
                for reference in references:
                    obj = reference.get_object()
                    subtype = str(obj.get("/Subtype", "Unknown")).lstrip("/")
                    contents = str(obj.get("/Contents", "") or "")
                    title = str(obj.get("/T", "") or "")
                    field_type = str(obj.get("/FT", "") or "").lstrip("/")
                    value = str(obj.get("/V", "") or "")
                    try:
                        rect = tuple(float(v) for v in obj.get("/Rect", []))
                    except Exception:
                        rect = ()
                    result.append(
                        AnnotationInfo(
                            page_index=page_index,
                            subtype=subtype,
                            contents=contents,
                            title=title,
                            field_type=field_type,
                            value=value,
                            rect=rect,
                        )
                    )
            except Exception:
                continue
        return result

    def _check_page(self, page_index: int) -> None:
        if self._pdf is None:
            raise PdfDocumentError("文档已关闭。")
        if not 0 <= page_index < self.page_count:
            raise IndexError("page_index out of range")

    def close(self) -> None:
        if self._pdf is not None:
            try:
                self._pdf.close()
            except Exception:
                pass
            self._pdf = None
        if self._stream is not None:
            try:
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self._reader = None
