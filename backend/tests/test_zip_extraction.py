"""Tests for ZIP and archive extraction support (#58)."""
import os
import io
import zipfile
import tempfile
import pytest
from unittest.mock import patch, MagicMock

from app.services.pdf_extraction import (
    detectar_formato,
    extrair_de_arquivo,
    extrair_de_zip,
    extrair_de_arquivo_comprimido,
    _MAGIC_PDF,
    _MAGIC_ZIP,
)


# ── detectar_formato ──────────────────────────────────────────────────────

class TestDetectarFormato:
    def test_detect_pdf(self, tmp_path):
        pdf_file = tmp_path / "test.pdf"
        pdf_file.write_bytes(_MAGIC_PDF + b"%PDF-1.4 fake content")
        assert detectar_formato(str(pdf_file)) == 'pdf'

    def test_detect_zip(self, tmp_path):
        zip_file = tmp_path / "test.zip"
        zip_file.write_bytes(_MAGIC_ZIP + b"\x00" * 100)
        assert detectar_formato(str(zip_file)) == 'zip'

    def test_detect_unknown(self, tmp_path):
        unknown_file = tmp_path / "test.xyz"
        unknown_file.write_bytes(b"random bytes here")
        assert detectar_formato(str(unknown_file)) == 'desconhecido'

    def test_detect_nonexistent(self):
        assert detectar_formato("/nonexistent/file.pdf") == 'desconhecido'


# ── extrair_de_zip ────────────────────────────────────────────────────────

class TestExtrairDeZip:
    def test_zip_with_pdfs(self, tmp_path, monkeypatch):
        """Test ZIP containing PDF files extracts text from all."""
        fake_pdf_content = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R>>endobj\nxref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \ntrailer<</Size 4/Root 1 0 R>>\nstartxref\n190\n%%EOF"

        zip_path = tmp_path / "test.zip"
        with zipfile.ZipFile(str(zip_path), 'w') as zf:
            zf.writestr("doc1.pdf", fake_pdf_content)
            zf.writestr("readme.txt", "This is not a PDF")

        mock_extract = MagicMock(return_value={
            "texto": "texto determinístico do PDF",
            "paginas_processadas": 1,
            "ocr_aplicado": False,
            "metodo": "pdfplumber",
        })
        monkeypatch.setattr("app.services.pdf_extraction.extrair_texto_pdf", mock_extract)

        result = extrair_de_zip(str(zip_path))
        assert result["metodo"] == "zip_pdf_extraction"
        assert result["arquivos_no_zip"] == 1
        assert result["paginas_processadas"] == 1
        mock_extract.assert_called_once()

    def test_zip_empty(self, tmp_path):
        """Test empty ZIP returns empty result."""
        zip_path = tmp_path / "empty.zip"
        with zipfile.ZipFile(str(zip_path), 'w') as zf:
            pass

        result = extrair_de_zip(str(zip_path))
        assert result["texto"] == ""
        assert result["arquivos_no_zip"] == 0

    def test_zip_nonexistent(self):
        """Test nonexistent file returns error."""
        result = extrair_de_zip("/nonexistent/file.zip")
        assert result["metodo"] == "erro_arquivo_nao_encontrado"

    def test_zip_corrupted(self, tmp_path):
        """Test corrupted ZIP returns error."""
        zip_path = tmp_path / "corrupted.zip"
        zip_path.write_bytes(b"PK\x03\x04corrupted data here")

        result = extrair_de_zip(str(zip_path))
        assert "erro" in result["metodo"]


# ── extrair_de_arquivo (universal entry point) ────────────────────────────

class TestExtrairDeArquivo:
    def test_delegates_to_pdf(self, tmp_path):
        """Test that PDF files are delegated to extrair_texto_pdf."""
        pdf_file = tmp_path / "test.pdf"
        pdf_file.write_bytes(_MAGIC_PDF + b"fake pdf content")

        with patch('app.services.pdf_extraction.extrair_texto_pdf') as mock:
            mock.return_value = {"texto": "test", "paginas_processadas": 1, "ocr_aplicado": False, "metodo": "pdfplumber"}
            result = extrair_de_arquivo(str(pdf_file))
            mock.assert_called_once()

    def test_delegates_to_zip(self, tmp_path):
        """Test that ZIP files are delegated to extrair_de_zip."""
        zip_file = tmp_path / "test.zip"
        zip_file.write_bytes(_MAGIC_ZIP + b"\x00" * 100)

        with patch('app.services.pdf_extraction.extrair_de_zip') as mock:
            mock.return_value = {"texto": "test", "paginas_processadas": 0, "ocr_aplicado": False, "metodo": "zip"}
            result = extrair_de_arquivo(str(zip_file))
            mock.assert_called_once()

    def test_unknown_format_fallback(self, tmp_path):
        """Test that unknown formats fall back to PDF extraction."""
        unknown = tmp_path / "test.xyz"
        unknown.write_bytes(b"random content")

        with patch('app.services.pdf_extraction.extrair_texto_pdf') as mock:
            mock.return_value = {"texto": "", "paginas_processadas": 0, "ocr_aplicado": False, "metodo": "pdfplumber"}
            result = extrair_de_arquivo(str(unknown))
            mock.assert_called_once()
