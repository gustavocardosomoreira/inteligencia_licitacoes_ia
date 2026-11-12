import pdfplumber
import pdf2image
import pytesseract

from app.services.pdf_extraction import (
    OCR_RENDER_MAX_PIXELS_PER_PAGE,
    _extrair_ocr_tesseract,
    _iter_pdf_image_batches,
    extrair_texto_pdf,
)


def test_pdf_extractor_releases_each_page_cache_after_text_extraction(tmp_path, monkeypatch):
    class FakePage:
        def __init__(self, number: int):
            self.number = number
            self.close_calls = 0

        def extract_text(self):
            return f"Página {self.number}. " + ("conteúdo textual suficiente " * 8)

        def close(self):
            self.close_calls += 1

    pages = [FakePage(1), FakePage(2), FakePage(3)]

    class FakePDF:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        @property
        def pages(self):
            return pages

    monkeypatch.setattr(pdfplumber, "open", lambda _path: FakePDF())
    path = tmp_path / "cached-pages.pdf"
    path.write_bytes(b"%PDF-diagnostic")

    result = extrair_texto_pdf(str(path), max_pages=3)

    assert result["metodo"] == "pdfplumber"
    assert result["paginas_processadas"] == 3
    assert [page.close_calls for page in pages] == [1, 1, 1]


def test_tesseract_ocr_uses_available_language_when_portuguese_data_is_missing(monkeypatch):
    monkeypatch.setattr(pytesseract, "get_languages", lambda config="": ["eng", "osd"])
    monkeypatch.setattr(pdf2image, "convert_from_path", lambda *_args, **_kwargs: [object()])
    used_languages = []

    def image_to_string(_image, *, lang):
        used_languages.append(lang)
        if lang == "por":
            raise RuntimeError("por.traineddata missing")
        return "texto reconhecido"

    monkeypatch.setattr(pytesseract, "image_to_string", image_to_string)

    result = _extrair_ocr_tesseract("dummy.pdf", max_pages=1)

    assert result is not None
    assert result["texto"] == "texto reconhecido"
    assert result["metodo"] == "tesseract"
    assert used_languages == ["eng"]


def test_tesseract_ocr_bounds_pdf_render_batches_and_releases_images(monkeypatch):
    monkeypatch.setattr(pytesseract, "get_languages", lambda config="": ["por"])
    render_calls = []
    rendered_images = []

    class FakeImage:
        def __init__(self, page_number):
            self.page_number = page_number
            self.closed = False

        def close(self):
            self.closed = True

    def convert_from_path(_path, *, first_page, last_page, **_kwargs):
        render_calls.append((first_page, last_page))
        images = [FakeImage(page) for page in range(first_page, last_page + 1)]
        rendered_images.extend(images)
        return images

    monkeypatch.setattr(pdf2image, "convert_from_path", convert_from_path)
    monkeypatch.setattr(
        pytesseract,
        "image_to_string",
        lambda image, *, lang: f"pagina {image.page_number}",
    )

    max_batch_pages = 5
    requested_pages = max_batch_pages * 2 + 1
    result = _extrair_ocr_tesseract("dummy.pdf", max_pages=requested_pages)

    assert result is not None
    assert result["paginas_processadas"] == requested_pages
    assert all((last - first + 1) <= max_batch_pages for first, last in render_calls)
    assert len(render_calls) == 3
    assert all(image.closed for image in rendered_images)


def test_pdf_render_caps_pixels_for_oversized_page_geometry(monkeypatch):
    class FakePage:
        width = 2480
        height = 3507

    class FakePDF:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        pages = [FakePage() for _ in range(7)]

    monkeypatch.setattr(pdfplumber, "open", lambda _path: FakePDF())
    render_kwargs = []

    def convert_from_path(_path, **kwargs):
        render_kwargs.append(kwargs)
        return [object()]

    monkeypatch.setattr(pdf2image, "convert_from_path", convert_from_path)

    batches = _iter_pdf_image_batches("oversized-pages.pdf", max_pages=4)
    next(batches)

    dpi = render_kwargs[0]["dpi"]
    projected_pixels = (2480 * dpi / 72) * (3507 * dpi / 72)

    assert dpi < 200
    assert projected_pixels <= OCR_RENDER_MAX_PIXELS_PER_PAGE


def test_pdf_render_keeps_normal_pages_at_default_dpi(monkeypatch):
    class FakePage:
        width = 595
        height = 842

    class FakePDF:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        pages = [FakePage()]

    monkeypatch.setattr(pdfplumber, "open", lambda _path: FakePDF())
    render_kwargs = []

    def convert_from_path(_path, **kwargs):
        render_kwargs.append(kwargs)
        return [object()]

    monkeypatch.setattr(pdf2image, "convert_from_path", convert_from_path)

    batches = _iter_pdf_image_batches("a4.pdf", max_pages=1)
    next(batches)

    assert render_kwargs[0]["dpi"] == 200
