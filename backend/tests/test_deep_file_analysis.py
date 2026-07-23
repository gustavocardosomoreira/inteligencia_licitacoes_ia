import json
import pytest
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.models import ResultadoPesquisaMercado, ValorExtraido
from app.services.pdf_extraction import extrair_texto_pdf
from app.services.maestro_agent import MaestroAgentService

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()



def test_pdf_extraction_file_not_found():
    res = extrair_texto_pdf("caminho_inexistente_12345.pdf")
    assert res["texto"] == ""
    assert res["ocr_aplicado"] is False
    assert res["metodo"] == "erro_arquivo_nao_encontrado"


def test_maestro_varredura_rapida(db_session: Session):
    # Setup workspace e candidatos
    ws = Workspace(
        descricao_necessidade="Manutenção de ar condicionado",
        criterios_json=json.dumps({"objeto": "Manutenção de ar condicionado"}),
        status="ready"
    )
    db_session.add(ws)
    db_session.commit()

    cand1 = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="12345-1-000001/2025",
        title="Pregão Ar Condicionado",
        triagem_resultado="MATCH",
        arquivos_json=json.dumps([
            {"id": 4, "titulo": "Termo de Referencia.pdf", "tipo_documento_id": 4}
        ])
    )
    cand2 = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="12345-1-000002/2025",
        title="Edital Genérico",
        triagem_resultado="PARCIAL",
        arquivos_json=json.dumps([
            {"id": 2, "titulo": "Edital.pdf", "tipo_documento_id": 2}
        ])
    )
    cand3 = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="12345-1-000003/2025",
        title="Sem arquivos",
        triagem_resultado="DISCARD",
        arquivos_json=json.dumps([])
    )

    db_session.add_all([cand1, cand2, cand3])
    db_session.commit()

    agent = MaestroAgentService()
    res = agent.executar_varredura_rapida(db_session, ws.id)

    assert res["total_avaliados"] == 2  # Apenas MATCH e PARCIAL entram na varredura
    assert res["resumo_potenciais"]["ALTO"] == 1
    assert res["resumo_potenciais"]["MÉDIO"] == 1

    db_session.refresh(cand1)
    db_session.refresh(cand2)
    assert cand1.potencial_aprofundamento == "ALTO"
    assert cand1.analise_profunda_status == "scanned"
    assert cand2.potencial_aprofundamento == "MÉDIO"


@patch("app.services.maestro_agent.extrair_texto_pdf")
@patch("app.services.maestro_agent.IngestionService")
def test_maestro_analise_profunda_amostra(mock_ingestion_cls, mock_extrair_pdf, db_session: Session):
    mock_ingestion = MagicMock()
    mock_ingestion.download_e_armazenar_arquivo.return_value = "/tmp/mock_doc.pdf"
    mock_ingestion_cls.return_value = mock_ingestion

    mock_extrair_pdf.return_value = {
        "texto": "Planilha Orçamentária: Item 1: Manutenção de Split, Qtd: 10 un, Valor Unitário: R$ 500,00, Valor Total: R$ 5.000,00.",
        "paginas_processadas": 1,
        "ocr_aplicado": False,
        "metodo": "pdfplumber"
    }

    mock_llm = MagicMock()
    mock_resultado_pydantic = ResultadoPesquisaMercado(
        escopo_contratado="Manutenção de 10 unidades de ar condicionado split.",
        especificacoes_tecnicas=["Atendimento em até 24h"],
        valores_encontrados=True,
        valores_em_anexo_externo=False,
        itens_precificados=[
            ValorExtraido(
                descricao_item="Manutenção de Split",
                quantidade=10,
                unidade="un",
                valor_unitario=500.0,
                valor_total=5000.0,
                referencia_clausula="Planilha Orçamentária"
            )
        ],
        valor_global_estimado=5000.0,
        regime_execucao="Empreitada por Preço Global",
        vigencia_meses=12,
        compatibilidade_referencia="ALTA"
    )

    ws = Workspace(
        descricao_necessidade="Manutenção de ar condicionado",
        criterios_json=json.dumps({"objeto": "Manutenção de ar condicionado"}),
        status="ready"
    )
    db_session.add(ws)
    db_session.commit()

    cand = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="12345-1-000001/2025",
        title="Pregão Ar Condicionado",
        triagem_resultado="MATCH",
        potencial_aprofundamento="ALTO",
        analise_profunda_status="scanned",
        arquivos_json=json.dumps([
            {"id": 4, "titulo": "Termo_de_Referencia.pdf", "tipo_documento_id": 4, "url": "http://example.com/doc.pdf"}
        ])
    )
    db_session.add(cand)
    db_session.commit()

    agent = MaestroAgentService(llm=mock_llm, ingestion_service=mock_ingestion)

    with patch("langchain_core.runnables.RunnableSequence.invoke", return_value=mock_resultado_pydantic):
        resultados = agent.executar_analise_profunda_amostra(
            db=db_session,
            workspace_id=ws.id,
            limit=1,
            apenas_potencial="ALTO"
        )

    assert len(resultados) == 1
    assert resultados[0]["analise_profunda"]["compatibilidade_referencia"] == "ALTA"
    assert resultados[0]["analise_profunda"]["valor_global_estimado"] == 5000.0

    db_session.refresh(cand)
    assert cand.analise_profunda_status == "analyzed"
    assert cand.analise_profunda_json is not None
