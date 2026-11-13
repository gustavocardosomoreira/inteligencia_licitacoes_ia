import os
import io
import zipfile
import logging
import hashlib
from typing import Dict, Any, Optional, List

logger = logging.getLogger(__name__)

# pdf2image materializes every requested page as a full raster image. Keeping a
# document-sized list of those images can exceed the backend cgroup memory
# before OCR even starts. Bound both the batch size and pathological raster
# dimensions while preserving the normal 200-DPI path and OCR engine.
OCR_RENDER_BATCH_PAGES = 4
OCR_RENDER_DPI = 200
OCR_RENDER_MAX_PIXELS_PER_PAGE = 12_000_000

# Magic bytes for common file formats
_MAGIC_PDF = b'%PDF'
_MAGIC_ZIP = b'PK\x03\x04'
_MAGIC_RAR = b'Rar!\x1a\x07'
_MAGIC_7Z = b'7z\xbc\xaf\x27\x1c'


def detectar_formato(filepath: str) -> str:
    """
    Detecta o formato do arquivo pelos magic bytes.
    Retorna: 'pdf', 'zip', 'rar', '7z', ou 'desconhecido'.
    """
    try:
        with open(filepath, 'rb') as f:
            header = f.read(8)
        if header.startswith(_MAGIC_PDF):
            return 'pdf'
        if header.startswith(_MAGIC_ZIP):
            return 'zip'
        if header.startswith(_MAGIC_RAR):
            return 'rar'
        if header.startswith(_MAGIC_7Z):
            return '7z'
    except Exception as e:
        logger.warning(f"Erro ao detectar formato de {filepath}: {e}")
    return 'desconhecido'

def detectar_formato_by_bytes(data: bytes) -> str:
    """Detect format from raw bytes."""
    header = data[:8]
    if header.startswith(_MAGIC_PDF):
        return 'pdf'
    if header.startswith(_MAGIC_ZIP):
        return 'zip'
    if header.startswith(_MAGIC_RAR):
        return 'rar'
    if header.startswith(_MAGIC_7Z):
        return '7z'
    return 'desconhecido'


def extrair_de_arquivo(filepath: str, max_pages: int = 100, *, first_page: int = 1) -> Dict[str, Any]:
    """
    Ponto de entrada universal para extração de texto.
    Detecta automaticamente o formato e delega para o extrator adequado.
    Suporta: PDF, ZIP (com PDFs internos), RAR, 7Z. ``first_page`` é uma
    página PDF física (1-indexed); ``max_pages`` limita o tamanho da faixa.
    Arquivos compactados não têm uma numeração global de páginas.
    """
    before = _source_file_hash(filepath)
    result = _extrair_de_arquivo(filepath, max_pages=max_pages, first_page=first_page)
    after = _source_file_hash(filepath)
    if before is not None and before == after:
        return {**result, "source_hash": before}
    if result.get("texto"):
        return {"texto": "", "paginas_processadas": 0, "ocr_aplicado": False, "metodo": "erro_fonte_alterada"}
    return result


def _source_file_hash(filepath: str) -> Optional[str]:
    """Bind a range extraction to the same bytes later frozen as its proof."""
    try:
        with open(filepath, "rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError:
        return None


def _extrair_de_arquivo(filepath: str, max_pages: int, *, first_page: int) -> Dict[str, Any]:
    if type(first_page) is not int or first_page < 1 or type(max_pages) is not int or max_pages < 1:
        raise ValueError("first_page and max_pages must be positive integers")
    formato = detectar_formato(filepath)

    if formato == 'pdf':
        if first_page != 1:
            return extrair_texto_pdf(filepath, max_pages=max_pages, first_page=first_page)
        return extrair_texto_pdf(filepath, max_pages=max_pages)

    if first_page != 1 and formato in ('zip', 'rar', '7z'):
        raise ValueError("page ranges require an individual PDF, not an archive")

    if formato == 'zip':
        return extrair_de_zip(filepath, max_pages=max_pages)

    if formato in ('rar', '7z'):
        return extrair_de_arquivo_comprimido(filepath, formato=formato, max_pages=max_pages)

    # Fallback: tenta como PDF
    logger.warning(f"Formato desconhecido para {filepath}, tentando como PDF...")
    return extrair_texto_pdf(filepath, max_pages=max_pages, **({"first_page": first_page} if first_page != 1 else {}))


def extrair_de_zip(filepath: str, max_pages: int = 100) -> Dict[str, Any]:
    """
    Extrai texto de PDFs dentro de um arquivo ZIP.
    Implementa limites de segurança (max depth 2, max 20 files).
    """
    return _extrair_zip_recursivo(filepath, current_depth=1, max_depth=2, max_files=20, max_pages=max_pages, files_processed=0)

def _extrair_zip_recursivo(filepath: str, current_depth: int, max_depth: int, max_files: int, max_pages: int, files_processed: int) -> Dict[str, Any]:
    if not os.path.exists(filepath):
        return {"texto": "", "paginas_processadas": 0, "ocr_aplicado": False, "metodo": "erro_arquivo_nao_encontrado", "arquivos_extraidos": []}

    textos: List[str] = []
    arquivos_extraidos: List[Dict[str, Any]] = []
    total_paginas = 0
    ocr_usado = False

    try:
        with zipfile.ZipFile(filepath, 'r') as zf:
            for entry in zf.infolist():
                if files_processed >= max_files:
                    logger.warning(f"Limite de {max_files} arquivos atingido no ZIP {filepath}.")
                    break
                
                if entry.is_dir():
                    continue

                try:
                    with zf.open(entry) as f:
                        header = f.read(8)
                        f.seek(0)
                        
                        import tempfile
                        fmt = "desconhecido"
                        if header.startswith(_MAGIC_PDF):
                            fmt = "pdf"
                        elif header.startswith(_MAGIC_ZIP):
                            fmt = "zip"
                        elif header.startswith(_MAGIC_RAR):
                            fmt = "rar"
                        elif header.startswith(_MAGIC_7Z):
                            fmt = "7z"
                            
                        if fmt == "desconhecido":
                            continue

                        with tempfile.NamedTemporaryFile(suffix=f'.{fmt}', delete=False) as tmp:
                            tmp.write(f.read())
                            tmp_path = tmp.name
                except Exception as e:
                    logger.warning(f"Erro ao ler entrada {entry.filename} do ZIP: {e}")
                    continue

                try:
                    nome_sanitizado = os.path.basename(entry.filename)
                    if not nome_sanitizado:
                        nome_sanitizado = entry.filename.replace("/", "_")
                        
                    if fmt == "pdf":
                        result = extrair_texto_pdf(tmp_path, max_pages=max_pages)
                        if result.get("texto"):
                            textos.append(f"--- {nome_sanitizado} ---\n{result['texto']}")
                            total_paginas += result.get("paginas_processadas", 0)
                            if result.get("ocr_aplicado"):
                                ocr_usado = True
                            files_processed += 1
                            arquivos_extraidos.append({
                                "nome_arquivo": nome_sanitizado,
                                "source_type": fmt,
                                "texto": result["texto"],
                                "paginas_processadas": result.get("paginas_processadas", 0)
                            })
                    elif fmt == "zip" and current_depth < max_depth:
                        sub_result = _extrair_zip_recursivo(
                            tmp_path, 
                            current_depth=current_depth + 1, 
                            max_depth=max_depth, 
                            max_files=max_files, 
                            max_pages=max_pages,
                            files_processed=files_processed
                        )
                        if sub_result.get("texto"):
                            textos.append(sub_result["texto"])
                            total_paginas += sub_result.get("paginas_processadas", 0)
                            if sub_result.get("ocr_aplicado"):
                                ocr_usado = True
                            files_processed += len(sub_result.get("arquivos_extraidos", []))
                            arquivos_extraidos.extend(sub_result.get("arquivos_extraidos", []))
                finally:
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
    except zipfile.BadZipFile:
        logger.error(f"Arquivo ZIP corrompido: {filepath}")
        return {"texto": "", "paginas_processadas": 0, "ocr_aplicado": False, "metodo": "erro_zip_corrompido", "arquivos_extraidos": []}
    except Exception as e:
        logger.error(f"Erro ao processar ZIP {filepath}: {e}")
        return {"texto": "", "paginas_processadas": 0, "ocr_aplicado": False, "metodo": "erro_zip", "arquivos_extraidos": []}

    texto_compilado = "\n\n".join(textos).strip()
    return {
        "texto": texto_compilado,
        "paginas_processadas": total_paginas,
        "ocr_aplicado": ocr_usado,
        "metodo": "zip_pdf_extraction",
        "arquivos_no_zip": len(arquivos_extraidos),
        "arquivos_extraidos": arquivos_extraidos
    }


def extrair_de_arquivo_comprimido(filepath: str, formato: str = "rar", max_pages: int = 100) -> Dict[str, Any]:
    """
    Extrai texto de PDFs dentro de arquivos RAR ou 7Z.
    Requer py7zr para 7Z e rarfile para RAR.
    """
    if not os.path.exists(filepath):
        return {"texto": "", "paginas_processadas": 0, "ocr_aplicado": False, "metodo": "erro_arquivo_nao_encontrado"}

    textos: List[str] = []
    total_paginas = 0
    ocr_usado = False
    arquivos_processados = 0

    try:
        if formato == '7z':
            import py7zr
            with py7zr.SevenZipFile(filepath, 'r') as sz:
                import tempfile
                with tempfile.TemporaryDirectory() as tmpdir:
                    sz.extractall(tmpdir)
                    for root, dirs, files in os.walk(tmpdir):
                        for fname in files:
                            fpath = os.path.join(root, fname)
                            fmt = detectar_formato(fpath)
                            if fmt == 'pdf':
                                result = extrair_texto_pdf(fpath, max_pages=max_pages)
                                if result.get("texto"):
                                    textos.append(f"--- {fname} ---\n{result['texto']}")
                                    total_paginas += result.get("paginas_processadas", 0)
                                    if result.get("ocr_aplicado"):
                                        ocr_usado = True
                                    arquivos_processados += 1

        elif formato == 'rar':
            import rarfile
            with rarfile.RarFile(filepath, 'r') as rf:
                import tempfile
                with tempfile.TemporaryDirectory() as tmpdir:
                    rf.extractall(tmpdir)
                    for root, dirs, files in os.walk(tmpdir):
                        for fname in files:
                            fpath = os.path.join(root, fname)
                            fmt = detectar_formato(fpath)
                            if fmt == 'pdf':
                                result = extrair_texto_pdf(fpath, max_pages=max_pages)
                                if result.get("texto"):
                                    textos.append(f"--- {fname} ---\n{result['texto']}")
                                    total_paginas += result.get("paginas_processadas", 0)
                                    if result.get("ocr_aplicado"):
                                        ocr_usado = True
                                    arquivos_processados += 1
    except ImportError as e:
        logger.warning(f"Biblioteca ausente para formato {formato}: {e}")
        return {"texto": "", "paginas_processadas": 0, "ocr_aplicado": False, "metodo": f"erro_biblioteca_{formato}"}
    except Exception as e:
        logger.error(f"Erro ao processar {formato.upper()} {filepath}: {e}")
        return {"texto": "", "paginas_processadas": 0, "ocr_aplicado": False, "metodo": f"erro_{formato}"}

    texto_compilado = "\n\n".join(textos).strip()
    return {
        "texto": texto_compilado,
        "paginas_processadas": total_paginas,
        "ocr_aplicado": ocr_usado,
        "metodo": f"{formato}_pdf_extraction",
        "arquivos_no_archive": arquivos_processados,
    }

def extrair_texto_pdf(filepath: str, max_pages: int = 100, *, first_page: int = 1) -> Dict[str, Any]:
    """
    Extrai o conteúdo textual de um arquivo PDF local.
    
    Estratégia em camadas:
    1. Tenta extração de texto nativa via `pdfplumber`.
    2. Se a densidade de texto for muito baixa (PDF escaneado/imagem):
       a) Tenta OCR via Google Cloud Vision API.
       b) Em caso de ausência de credenciais GCP/erro, aplica fallback para `pytesseract`.
    3. Trunca o resultado se ultrapassar `max_pages`.
    
    Retorna um dicionário com:
    - 'texto': texto completo compilado
    - 'paginas_processadas': número de páginas lidas
    - 'ocr_aplicado': bool indicando se usou OCR
    - 'metodo': 'pdfplumber', 'gcp_vision', ou 'tesseract'
    """
    if type(first_page) is not int or first_page < 1 or type(max_pages) is not int or max_pages < 1:
        raise ValueError("first_page and max_pages must be positive integers")
    if not os.path.exists(filepath):
        logger.error(f"Arquivo PDF não encontrado: {filepath}")
        return {"texto": "", "paginas_processadas": 0, "ocr_aplicado": False, "metodo": "erro_arquivo_nao_encontrado"}

    paginas_texto = []
    total_paginas = None
    ocr_necessario = False
    
    # 1. Extração Nativa com pdfplumber
    try:
        import pdfplumber
        with pdfplumber.open(filepath) as pdf:
            total_paginas = len(pdf.pages)
            inicio = first_page - 1
            fim = min(total_paginas, inicio + max_pages)
            limite = max(0, fim - inicio)
            
            for i in range(inicio, fim):
                page = pdf.pages[i]
                try:
                    txt = page.extract_text() or ""
                    paginas_texto.append(txt)
                finally:
                    # pdfplumber/pdfminer cache layout and object graphs on each
                    # Page.  Keeping every processed page cached until PDF.close()
                    # makes RSS grow roughly with the whole document.  Release
                    # those caches as soon as their text has been captured.
                    page.close()
            
            texto_compilado = "\n".join(paginas_texto).strip()
            
            # Se a média de caracteres por página for inferior a 50, consideramos que é um PDF escaneado
            char_count = len(texto_compilado)
            if limite > 0 and (char_count / limite) < 50:
                logger.info(f"PDF {filepath} possui densidade de texto baixa ({char_count} chars em {limite} pgs). Acionando OCR...")
                ocr_necessario = True
            else:
                return {
                    "texto": texto_compilado,
                    "paginas_processadas": limite,
                    "paginas_total": total_paginas,
                    "limite_paginas": max_pages,
                    "pagina_inicial": first_page,
                    "paginas": [
                        {"pagina": first_page + i, "texto": text}
                        for i, text in enumerate(paginas_texto)
                    ],
                    "ocr_aplicado": False,
                    "metodo": "pdfplumber"
                }
    except Exception as e:
        logger.warning(f"Falha na extração nativa via pdfplumber em {filepath}: {e}. Tentando OCR...")
        ocr_necessario = True

    # 2. Se OCR for necessário, tenta GCP Vision primeiro
    if ocr_necessario:
        gcp_res = _extrair_ocr_gcp_vision(filepath, max_pages=max_pages, first_page=first_page)
        if gcp_res and gcp_res.get("texto"):
            gcp_res.update(paginas_total=total_paginas, limite_paginas=max_pages, pagina_inicial=first_page)
            return gcp_res
        
        # Fallback para Tesseract
        tess_res = _extrair_ocr_tesseract(filepath, max_pages=max_pages, first_page=first_page)
        if tess_res:
            tess_res.update(paginas_total=total_paginas, limite_paginas=max_pages, pagina_inicial=first_page)
            return tess_res

    # Se tudo falhar, retorna o texto nativo (mesmo que parcial/vazio)
    return {
        "texto": "\n".join(paginas_texto).strip(),
        "paginas_processadas": len(paginas_texto),
        "paginas_total": total_paginas,
        "limite_paginas": max_pages,
        "pagina_inicial": first_page,
        "paginas": [{"pagina": first_page + i, "texto": text} for i, text in enumerate(paginas_texto)],
        "ocr_aplicado": False,
        "metodo": "pdfplumber_parcial"
    }


def _extrair_ocr_gcp_vision(filepath: str, max_pages: int = 20, *, first_page: int = 1) -> Optional[Dict[str, Any]]:
    """Tenta realizar OCR via Google Cloud Vision API se credenciais estiverem disponíveis."""
    try:
        from google.cloud import vision
        # Requer GOOGLE_APPLICATION_CREDENTIALS configurado no ambiente
        if not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
            logger.debug("GOOGLE_APPLICATION_CREDENTIALS não configurado. Pulando GCP Vision.")
            return None

        client = vision.ImageAnnotatorClient()
        
        textos_ocr = []
        paginas_texto = []
        paginas_processadas = 0
        for images in _iter_pdf_image_batches(filepath, max_pages=max_pages, first_page=first_page):
            try:
                for img in images:
                    with io.BytesIO() as buf:
                        img.save(buf, format="JPEG")
                        content = buf.getvalue()

                    image = vision.Image(content=content)
                    response = client.text_detection(image=image)
                    paginas_processadas += 1

                    text = response.text_annotations[0].description if response.text_annotations else ""
                    textos_ocr.append(text)
                    paginas_texto.append({"pagina": first_page + paginas_processadas - 1, "texto": text})
            finally:
                _close_rendered_images(images)

        if textos_ocr:
            return {
                "texto": "\n".join(textos_ocr).strip(),
                "paginas_processadas": paginas_processadas,
                "paginas": paginas_texto,
                "ocr_aplicado": True,
                "metodo": "gcp_vision"
            }
    except Exception as e:
        logger.warning(f"GCP Vision OCR indisponível ou falhou: {e}")
    
    return None


def _extrair_ocr_tesseract(filepath: str, max_pages: int = 20, *, first_page: int = 1) -> Optional[Dict[str, Any]]:
    """Fallback local para OCR usando pytesseract e pdf2image."""
    try:
        import pytesseract
        available_languages = set(pytesseract.get_languages(config=""))
        if "por" in available_languages:
            ocr_language = "por"
        elif "eng" in available_languages:
            ocr_language = "eng"
            logger.warning(
                "Tesseract sem dados de idioma português; usando inglês como fallback."
            )
        else:
            logger.error("Tesseract não possui idioma OCR utilizável instalado.")
            return None
        
        textos_ocr = []
        paginas_texto = []
        paginas_processadas = 0

        for images in _iter_pdf_image_batches(filepath, max_pages=max_pages, first_page=first_page):
            try:
                for img in images:
                    txt = pytesseract.image_to_string(img, lang=ocr_language)
                    textos_ocr.append(txt)
                    paginas_texto.append({"pagina": first_page + paginas_processadas, "texto": txt})
                    paginas_processadas += 1
            finally:
                _close_rendered_images(images)
            
        return {
            "texto": "\n".join(textos_ocr).strip(),
            "paginas_processadas": paginas_processadas,
            "paginas": paginas_texto,
            "ocr_aplicado": True,
            "metodo": "tesseract"
        }
    except Exception as e:
        logger.error(f"Tesseract OCR falhou para {filepath}: {e}")
    
    return None


def _iter_pdf_image_batches(filepath: str, *, max_pages: int, first_page: int = 1):
    """Yield bounded pdf2image batches and stop cleanly at the document EOF."""
    from pdf2image import convert_from_path

    page_sizes = _pdf_page_sizes_points(filepath, max_pages=max_pages, first_page=first_page)

    stop_page = first_page + max_pages - 1
    for batch_first_page in range(first_page, stop_page + 1, OCR_RENDER_BATCH_PAGES):
        last_page = min(batch_first_page + OCR_RENDER_BATCH_PAGES - 1, stop_page)
        batch_page_sizes = page_sizes[batch_first_page - first_page:last_page - first_page + 1]
        render_dpi = _bounded_ocr_render_dpi(batch_page_sizes)
        if render_dpi < OCR_RENDER_DPI:
            logger.info(
                "Limitando rasterização OCR de %s para %s DPI nas páginas %s-%s de %s",
                OCR_RENDER_DPI,
                render_dpi,
                batch_first_page,
                last_page,
                filepath,
            )
        images = convert_from_path(
            filepath,
            first_page=batch_first_page,
            last_page=last_page,
            dpi=render_dpi,
        )
        if not images:
            break
        yield images
        if len(images) < (last_page - batch_first_page + 1):
            break


def _pdf_page_sizes_points(filepath: str, *, max_pages: int, first_page: int = 1) -> List[tuple[float, float]]:
    """Read page geometry cheaply so OCR raster size can be bounded before Poppler runs."""
    try:
        import pdfplumber

        with pdfplumber.open(filepath) as pdf:
            sizes: List[tuple[float, float]] = []
            for page in pdf.pages[first_page - 1:first_page - 1 + max_pages]:
                width = float(getattr(page, "width", 0) or 0)
                height = float(getattr(page, "height", 0) or 0)
                if width > 0 and height > 0:
                    sizes.append((width, height))
                else:
                    sizes.append((0.0, 0.0))
            return sizes
    except Exception as exc:
        logger.debug("Não foi possível ler geometria das páginas para limitar OCR: %s", exc)
        return []


def _bounded_ocr_render_dpi(page_sizes: List[tuple[float, float]]) -> int:
    """Keep normal PDFs at 200 DPI while capping pathological page rasters."""
    valid_areas = [width * height for width, height in page_sizes if width > 0 and height > 0]
    if not valid_areas:
        return OCR_RENDER_DPI

    largest_area_points = max(valid_areas)
    projected_pixels = largest_area_points * (OCR_RENDER_DPI / 72) ** 2
    if projected_pixels <= OCR_RENDER_MAX_PIXELS_PER_PAGE:
        return OCR_RENDER_DPI

    bounded_dpi = int(
        (OCR_RENDER_MAX_PIXELS_PER_PAGE * 72 * 72 / largest_area_points) ** 0.5
    )
    return max(1, min(OCR_RENDER_DPI, bounded_dpi))


def _close_rendered_images(images) -> None:
    """Release PIL raster buffers as soon as an OCR batch is consumed."""
    for image in images:
        close = getattr(image, "close", None)
        if callable(close):
            close()
