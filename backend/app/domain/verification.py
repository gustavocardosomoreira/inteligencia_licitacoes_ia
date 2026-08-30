import re
from typing import List, Optional
from pydantic import BaseModel, Field

class VerificationResult(BaseModel):
    verified: bool
    pagina: Optional[int] = None
    match_details: Optional[str] = None

class ItemExtraido(BaseModel):
    descricao: str
    quantidade: float
    unidade: str
    valor_unitario: float
    valor_total: float
    modo_adjudicacao: str = "Por Item"
    item_key: Optional[str] = None
    evidence_quote: str
    verificado: bool = False
    pagina: Optional[int] = None

def _normalize_text(text: str) -> str:
    if not text:
        return ""
    
    text = text.lower()
    
    import unicodedata
    text = ''.join(c for c in unicodedata.normalize('NFD', text) if unicodedata.category(c) != 'Mn')
    
    # Remove R$ 
    text = re.sub(r'r\$\s*', '', text)
    
    # Remove punctuation
    text = re.sub(r'[^\w\s]', '', text)
    
    # Normalize whitespace
    text = re.sub(r'\s+', ' ', text).strip()
    
    return text

def _verificar_evidencia(quotes: List[str], pdf_text: str | dict) -> List[VerificationResult]:
    results = []
    
    # Normalize the entire pdf text depending on its type
    normalized_pages = {}
    if isinstance(pdf_text, dict):
        for page_num, text in pdf_text.items():
            normalized_pages[page_num] = _normalize_text(text)
    else:
        normalized_pages[None] = _normalize_text(pdf_text)
        
    for quote in quotes:
        norm_quote = _normalize_text(quote)
        if not norm_quote:
            results.append(VerificationResult(verified=False))
            continue
            
        found = False
        for page_num, norm_page_text in normalized_pages.items():
            if norm_quote in norm_page_text:
                results.append(VerificationResult(
                    verified=True, 
                    pagina=page_num,
                    match_details=f"Matched on page {page_num}" if page_num else "Matched"
                ))
                found = True
                break
                
        if not found:
            results.append(VerificationResult(verified=False))
            
    return results

