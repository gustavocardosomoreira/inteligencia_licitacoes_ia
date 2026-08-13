import os
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

def extrair_texto_pdf(filepath: str, max_pages: int = 100) -> Dict[str, Any]:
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
    if not os.path.exists(filepath):
        logger.error(f"Arquivo PDF não encontrado: {filepath}")
        return {"texto": "", "paginas_processadas": 0, "ocr_aplicado": False, "metodo": "erro_arquivo_nao_encontrado"}

    paginas_texto = []
    ocr_necessario = False
    
    # 1. Extração Nativa com pdfplumber
    try:
        import pdfplumber
        with pdfplumber.open(filepath) as pdf:
            total_paginas = len(pdf.pages)
            limite = min(total_paginas, max_pages)
            
            for i in range(limite):
                page = pdf.pages[i]
                txt = page.extract_text() or ""
                paginas_texto.append(txt)
            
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
                    "ocr_aplicado": False,
                    "metodo": "pdfplumber",
                    "paginas": paginas_texto
                }
    except Exception as e:
        logger.warning(f"Falha na extração nativa via pdfplumber em {filepath}: {e}. Tentando OCR...")
        ocr_necessario = True

    # 2. Se OCR for necessário, tenta GCP Vision primeiro
    if ocr_necessario:
        gcp_res = _extrair_ocr_gcp_vision(filepath, max_pages=max_pages)
        if gcp_res and gcp_res.get("texto"):
            return gcp_res
        
        # Fallback para Tesseract
        tess_res = _extrair_ocr_tesseract(filepath, max_pages=max_pages)
        if tess_res:
            return tess_res

    # Se tudo falhar, retorna o texto nativo (mesmo que parcial/vazio)
    return {
        "texto": "\n".join(paginas_texto).strip(),
        "paginas_processadas": len(paginas_texto),
        "ocr_aplicado": False,
        "metodo": "pdfplumber_parcial",
        "paginas": paginas_texto
    }



def _extrair_ocr_gcp_vision(filepath: str, max_pages: int = 20) -> Optional[Dict[str, Any]]:
    """Tenta realizar OCR via Google Cloud Vision API se credenciais estiverem disponíveis."""
    try:
        from google.cloud import vision
        # Requer GOOGLE_APPLICATION_CREDENTIALS configurado no ambiente
        if not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
            logger.debug("GOOGLE_APPLICATION_CREDENTIALS não configurado. Pulando GCP Vision.")
            return None

        client = vision.ImageAnnotatorClient()
        
        # Converte páginas do PDF para imagens
        from pdf2image import convert_from_path
        images = convert_from_path(filepath, first_page=1, last_page=max_pages)
        
        textos_ocr = []
        for img in images:
            import io
            buf = io.BytesIO()
            img.save(buf, format="JPEG")
            content = buf.getvalue()
            
            image = vision.Image(content=content)
            response = client.text_detection(image=image)
            
            if response.text_annotations:
                textos_ocr.append(response.text_annotations[0].description)

        if textos_ocr:
            return {
                "texto": "\n".join(textos_ocr).strip(),
                "paginas_processadas": len(images),
                "ocr_aplicado": True,
                "metodo": "gcp_vision"
            }
    except Exception as e:
        logger.warning(f"GCP Vision OCR indisponível ou falhou: {e}")
    
    return None


def _extrair_ocr_tesseract(filepath: str, max_pages: int = 20) -> Optional[Dict[str, Any]]:
    """Fallback local para OCR usando pytesseract e pdf2image."""
    try:
        import pytesseract
        from pdf2image import convert_from_path
        
        images = convert_from_path(filepath, first_page=1, last_page=max_pages)
        textos_ocr = []
        
        for img in images:
            txt = pytesseract.image_to_string(img, lang="por")
            textos_ocr.append(txt)
            
        return {
            "texto": "\n".join(textos_ocr).strip(),
            "paginas_processadas": len(images),
            "ocr_aplicado": True,
            "metodo": "tesseract"
        }
    except Exception as e:
        logger.error(f"Tesseract OCR falhou para {filepath}: {e}")
    
    return None
