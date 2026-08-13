import pytest
from app.domain.models import ItemExtraido, VerificationResult
from app.services.evidence_verification import normalizar_texto, _verificar_evidencia

def test_item_extraido_model():
    item = ItemExtraido(
        descricao="Cabo de cobre 2.5mm",
        quantidade=100.0,
        unidade="metro",
        valor_unitario=8.52,
        valor_total=852.0,
        evidence_quote="Cabo de cobre 2.5mm - 100m - R$ 8,52/m - Total R$ 852,00",
        verificado=True,
        pagina=3
    )
    assert item.descricao == "Cabo de cobre 2.5mm"
    assert item.pagina == 3
    assert item.verificado is True

def test_normalizar_texto():
    raw = "R$ 4.500,00  com   Acentuação & Espaços!"
    norm = normalizar_texto(raw)
    assert "4.500,00" in norm or "4500" in norm
    assert "acentuacao" in norm
    assert "espacos" in norm

def test_verificar_evidencia_exact_and_normalized_match():
    pdf_text = "Item 1: Subestação Elétrica 13.8kV modelo X1. Valor unitário R$ 45.000,00."
    paginas = [
        "Cabeçalho do Edital de Licitação",
        "Item 1: Subestação Elétrica 13.8kV modelo X1. Valor unitário R$ 45.000,00.",
        "Anexo com especificações complementares"
    ]
    
    quotes = [
        "Subestação Elétrica 13.8kV modelo X1",  # exact match on page 2
        "subestacao eletrica 13.8kv",            # normalized match on page 2
        "R$ 45.000,00",                          # price match on page 2
        "Item inexistente no documento"          # bad quote
    ]
    
    results = _verificar_evidencia(quotes, pdf_text=pdf_text, paginas=paginas)
    
    assert len(results) == 4
    assert results[0].verified is True
    assert results[0].pagina == 2
    
    assert results[1].verified is True
    assert results[1].pagina == 2
    
    assert results[2].verified is True
    assert results[2].pagina == 2
    
    assert results[3].verified is False
    assert results[3].pagina is None

def test_verificar_evidencia_numeric_formatting_variations():
    pdf_text = "Serviço de manutenção preventiva com valor de 4500.00 reais por mês."
    paginas = [pdf_text]
    
    # Quote has Brazilian currency format "R$ 4.500,00"
    quotes = ["4500.00", "R$ 4.500,00"]
    
    results = _verificar_evidencia(quotes, pdf_text=pdf_text, paginas=paginas)
    assert results[0].verified is True
    assert results[1].verified is True

def test_verificar_evidencia_empty_or_whitespace():
    pdf_text = "Algum texto no PDF"
    results = _verificar_evidencia(["", "   "], pdf_text=pdf_text)
    assert all(not r.verified for r in results)
