import os
import zipfile
import pytest
from unittest.mock import patch
from app.services.pdf_extraction import _extrair_zip_recursivo, _MAGIC_ZIP, _MAGIC_PDF

class TestExtrairZipRecursivo:
    @patch('app.services.pdf_extraction.extrair_texto_pdf')
    def test_max_depth_respected(self, mock_extrair, tmp_path):
        """Testa se o limite de profundidade (max_depth=2) impede extração infinita."""
        mock_extrair.return_value = {"texto": "Fake texto"}
        pdf_content = _MAGIC_PDF + b"%PDF-1.4\n"
        
        inner_zip = tmp_path / "inner.zip"
        with zipfile.ZipFile(str(inner_zip), 'w') as zf:
            zf.writestr("doc.pdf", pdf_content)
            
        outer_zip = tmp_path / "outer.zip"
        with zipfile.ZipFile(str(outer_zip), 'w') as zf:
            with open(inner_zip, 'rb') as f:
                zf.writestr("inner.zip", f.read())
                
        # This zip has depth 2 (outer -> inner -> pdf).
        # Should work if depth=2
        res = _extrair_zip_recursivo(str(outer_zip), 1, max_depth=2, max_files=20, max_pages=10, files_processed=0)
        assert res["arquivos_no_zip"] == 1
        
        # If max_depth is 1, it will not extract the inner zip
        res2 = _extrair_zip_recursivo(str(outer_zip), 1, max_depth=1, max_files=20, max_pages=10, files_processed=0)
        assert res2["arquivos_no_zip"] == 0

    @patch('app.services.pdf_extraction.extrair_texto_pdf')
    def test_max_files_respected(self, mock_extrair, tmp_path):
        """Testa se o max_files interrompe a extração ao atingir o limite."""
        mock_extrair.return_value = {"texto": "Fake texto"}
        zip_path = tmp_path / "many.zip"
        pdf_content = _MAGIC_PDF + b"%PDF-1.4\n"
        
        with zipfile.ZipFile(str(zip_path), 'w') as zf:
            for i in range(10):
                zf.writestr(f"doc_{i}.pdf", pdf_content)
                
        res = _extrair_zip_recursivo(str(zip_path), 1, max_depth=2, max_files=5, max_pages=10, files_processed=0)
        assert res["arquivos_no_zip"] == 5

    def test_json_array_registration(self, tmp_path):
        """Testa se arquivos_extraidos contém metadados individuais."""
        zip_path = tmp_path / "mixed.zip"
        pdf_content = _MAGIC_PDF + b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R>>endobj\nxref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \ntrailer<</Size 4/Root 1 0 R>>\nstartxref\n190\n%%EOF"
        
        with zipfile.ZipFile(str(zip_path), 'w') as zf:
            zf.writestr("test1.pdf", pdf_content)
            
        import tempfile
        import app.services.pdf_extraction
        # We don't mock pdfplumber here to do a real short run, or we mock extrair_texto_pdf
        
        with patch('app.services.pdf_extraction.extrair_texto_pdf') as mock:
            mock.return_value = {"texto": "Fake texto", "paginas_processadas": 2, "ocr_aplicado": False}
            res = _extrair_zip_recursivo(str(zip_path), 1, 2, 20, 10, 0)
            
            assert "arquivos_extraidos" in res
            assert len(res["arquivos_extraidos"]) == 1
            
            file_meta = res["arquivos_extraidos"][0]
            assert file_meta["nome_arquivo"] == "test1.pdf"
            assert file_meta["source_type"] == "pdf"
            assert file_meta["texto"] == "Fake texto"
            assert file_meta["paginas_processadas"] == 2
