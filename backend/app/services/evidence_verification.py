import re
import unicodedata
import logging
from typing import List, Optional
from app.domain.models import VerificationResult

logger = logging.getLogger(__name__)

def normalizar_texto(texto: str) -> str:
    """
    Normaliza texto removendo acentos, convertendo para minúsculas e colapsando espaços.
    """
    if not texto:
        return ""
    # Removendo acentuação
    nfkd = unicodedata.normalize('NFKD', texto)
    sem_acento = nfkd.encode('ASCII', 'ignore').decode('utf-8')
    # Minúsculas e colapso de espaços
    sem_acento = sem_acento.lower()
    return re.sub(r'\s+', ' ', sem_acento).strip()


def normalizar_numeros(texto: str) -> str:
    """
    Normaliza formatação numérica e símbolos de moeda para permitir casamento entre R$ 4.500,00 e 4500.00.
    """
    norm = normalizar_texto(texto)
    if not norm:
        return ""
    # Remove prefixos de moeda e palavras de moeda
    norm = re.sub(r'(r\$|\$|brl|reais)', '', norm)
    
    # Converte formatação brasileira 4.500,00 -> 4500.00 e 4500,00 -> 4500.00
    def replacer(match):
        val = match.group(0)
        if ',' in val and '.' in val:
            val = val.replace('.', '').replace(',', '.')
        elif ',' in val:
            val = val.replace(',', '.')
        return val

    norm = re.sub(r'\d[\d\.,]*\d|\d', replacer, norm)
    return re.sub(r'\s+', ' ', norm).strip()



def _verificar_evidencia(
    quotes: List[str],
    pdf_text: str,
    paginas: Optional[List[str]] = None
) -> List[VerificationResult]:
    """
    Verifica se uma lista de evidências (quotes) consta deterministicamente no texto do PDF.
    
    Tenta em ordem:
    1. Match exato na página ou no texto total
    2. Match com normalização de acentos/espaços
    3. Match com normalização de números e moedas
    """
    resultados: List[VerificationResult] = []
    pdf_text_norm = normalizar_texto(pdf_text)
    pdf_text_num = normalizar_numeros(pdf_text)

    paginas_norm = [normalizar_texto(p) for p in paginas] if paginas else []
    paginas_num = [normalizar_numeros(p) for p in paginas] if paginas else []

    for quote in quotes:
        if not quote or not quote.strip():
            resultados.append(VerificationResult(verified=False, pagina=None, match_details="Citação vazia"))
            continue

        q_clean = quote.strip()
        q_norm = normalizar_texto(q_clean)
        q_num = normalizar_numeros(q_clean)

        matched = False
        matched_page: Optional[int] = None
        match_details: str = ""

        # 1. Busca exata / normalizada por página
        if paginas:
            for idx, p_raw in enumerate(paginas, start=1):
                p_norm = paginas_norm[idx - 1]
                p_num = paginas_num[idx - 1]

                if q_clean in p_raw:
                    matched = True
                    matched_page = idx
                    match_details = "Match exato por página"
                    break
                elif q_norm and q_norm in p_norm:
                    matched = True
                    matched_page = idx
                    match_details = "Match normalizado por página"
                    break
                elif q_num and q_num in p_num:
                    matched = True
                    matched_page = idx
                    match_details = "Match numérico por página"
                    break

        # 2. Se não encontrou por página, busca no texto completo compilado
        if not matched:
            if q_clean in pdf_text:
                matched = True
                match_details = "Match exato global"
            elif q_norm and q_norm in pdf_text_norm:
                matched = True
                match_details = "Match normalizado global"
            elif q_num and q_num in pdf_text_num:
                matched = True
                match_details = "Match numérico global"

        resultados.append(VerificationResult(
            verified=matched,
            pagina=matched_page,
            match_details=match_details if matched else "Citação não localizada no documento"
        ))

    return resultados
