import pytest
from app.domain.verification import _verificar_evidencia, _normalize_text, VerificationResult, ItemExtraido

def test_normalize_text():
    # Accents and case
    assert _normalize_text("Atenção, o preço é MÍNIMO!") == "atencao o preco e minimo"
    
    # Whitespace
    assert _normalize_text("  This   is \n a \t test  ") == "this is a test"
    
    # Numeric formatting - collapse R$, dots, and commas
    assert _normalize_text("R$ 4.500,00") == "450000"
    assert _normalize_text("4500,00") == "450000"
    assert _normalize_text("R$ 4,50") == "450"

def test_verificar_evidencia_flat_text():
    pdf_text = "O valor total homologado foi de R$ 4.500,00 para a estufa agrícola."
    
    quotes = [
        "valor total homologado foi de R$ 4.500,00", # exact match before normalization
        "valor total homologado foi de 4500,00", # normalized match
        "estufa agricola", # unaccented match
        "trator agrícola" # should fail
    ]
    
    results = _verificar_evidencia(quotes, pdf_text)
    
    assert len(results) == 4
    assert results[0].verified == True
    assert results[1].verified == True
    assert results[2].verified == True
    assert results[3].verified == False

def test_verificar_evidencia_page_tracking():
    pdf_text = {
        1: "Capa do documento.",
        2: "O item 1 custa R$ 1.000,00.",
        3: "O item 2 custa R$ 2.000,00."
    }
    
    quotes = [
        "item 1 custa R$ 1.000,00",
        "item 2 custa",
        "item 3 custa"
    ]
    
    results = _verificar_evidencia(quotes, pdf_text)
    
    assert results[0].verified == True
    assert results[0].pagina == 2
    
    assert results[1].verified == True
    assert results[1].pagina == 3
    
    assert results[2].verified == False
    assert results[2].pagina is None

def test_item_extraido():
    item = ItemExtraido(
        descricao="Estufa",
        quantidade=1.0,
        unidade="UND",
        valor_unitario=1500.0,
        valor_total=1500.0,
        evidence_quote="estufa 1 UND 1500"
    )
    assert not item.verificado
    assert item.pagina is None
