import pytest
from app.domain.models import ContratacaoPNCP, CriteriosBusca, TipoClassificacao
from app.services.ingestion import _parse_search_item
from app.services.triage import _format_item_summary
from app.llm.prompts import TRIAGEM_TEMPLATE, TRIAGEM_BATCH_TEMPLATE


def test_parse_search_item_extracts_enhancement_metadata():
    raw_item = {
        "numeroControlePNCP": "12345678000199-1-000001/2026",
        "orgao_nome": "Prefeitura Teste",
        "modalidade_id": 6,
        "dataPublicacaoPncp": "2026-07-01T10:00:00",
        "dataEncerramentoProposta": "2026-08-01T17:00:00",
        "existeResultado": True,
        "valorTotalEstimado": 150000.0,
        "objetoCompra": "Aquisição de computadores de alto desempenho"
    }
    
    parsed = _parse_search_item(raw_item)
    
    assert isinstance(parsed, ContratacaoPNCP)
    assert parsed.numero_controle_pncp == "12345678000199-1-000001/2026"
    assert parsed.data_encerramento_proposta == "2026-08-01T17:00:00"
    assert parsed.existe_resultado is True


def test_format_item_summary_top_k_selection():
    items = []
    for i in range(1, 16):
        items.append({
            "numeroItem": i,
            "descricao": f"Item genérico {i}" if i != 12 else "Servidor de Banco de Dados de Alto Desempenho",
            "materialOuServicoNome": "Informática",
            "quantidade": 10,
            "valorUnitarioEstimado": 1000.0 + i * 50
        })
    
    metadata_dict = {"itens": items}
    
    summary = _format_item_summary(
        metadata_dict,
        objeto_referencia="Servidor de Banco de Dados",
        sinonimos=["Servidores", "Datacenter"],
        max_k=5
    )
    
    assert summary != ""
    assert "Servidor de Banco de Dados" in summary
    assert "Resumo Estatístico: 15 itens cadastrados no total" in summary
    assert "faixa de valor unitário:" in summary


def test_triage_prompts_contain_noise_disclaimer():
    assert "Diretriz sobre Itens do Edital" in TRIAGEM_TEMPLATE
    assert "Diretriz sobre Itens do Edital" in TRIAGEM_BATCH_TEMPLATE
    assert "NUNCA descarte um candidato se o Objeto principal da Licitação for aderente" in TRIAGEM_TEMPLATE
