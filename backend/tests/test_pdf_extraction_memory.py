import pdfplumber
import pdf2image
import pytesseract

from app.services.pdf_extraction import _extrair_ocr_tesseract, extrair_texto_pdf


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
