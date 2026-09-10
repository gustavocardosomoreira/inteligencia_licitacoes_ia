import pytest
import io
import json
from unittest.mock import patch, AsyncMock
from openpyxl import load_workbook
from fastapi.testclient import TestClient

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.report_service import calcular_estatisticas_art23, ReportService
from app.services.candidate_decision_service import CandidateDecisionService
from app.db.session import get_db

test_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

@pytest.fixture(autouse=True)
def setup_db():
    from main import app
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)
    from main import app
    app.dependency_overrides.pop(get_db, None)

def test_statistical_calculations_accuracy():
    # Test values: [100.0, 200.0, 300.0, 400.0, 500.0]
    valores = [100.0, 200.0, 300.0, 400.0, 500.0]
    stats = calcular_estatisticas_art23(valores, metrica_ref="mediana")

    assert stats["quantidade_amostras"] == 5
    assert stats["media"] == 300.0
    assert stats["mediana"] == 300.0
    assert stats["percentil_25"] == 150.0
    assert stats["percentil_75"] == 450.0
    assert stats["minimo"] == 100.0
    assert stats["maximo"] == 500.0
    assert stats["referencia_recomendada"] == 300.0
    assert stats["metrica_referencia"] == "mediana"

    # Test single sample
    stats_single = calcular_estatisticas_art23([250.0], metrica_ref="media")
    assert stats_single["quantidade_amostras"] == 1
    assert stats_single["media"] == 250.0
    assert stats_single["mediana"] == 250.0
    assert stats_single["referencia_recomendada"] == 250.0

    # Test empty sample
    stats_empty = calcular_estatisticas_art23([])
    assert stats_empty["quantidade_amostras"] == 0
    assert stats_empty["referencia_recomendada"] == 0.0

def test_excel_generation_three_tabs():
    service = ReportService()
    sample_data = {
        "workspace_id": "test-ws-123",
        "descricao_necessidade": "Aquisição de computadores desktop de alto desempenho",
        "data_geracao": "26/07/2026 02:30:00",
        "estatisticas": {
            "quantidade_amostras": 2,
            "media": 5500.0,
            "mediana": 5500.0,
            "percentil_25": 5000.0,
            "percentil_75": 6000.0,
            "desvio_padrao": 707.11,
            "minimo": 5000.0,
            "maximo": 6000.0,
            "referencia_recomendada": 5500.0,
            "metrica_referencia": "mediana"
        },
        "sintese_executiva": "Síntese executiva de teste.",
        "parecer_tecnico_auditavel": "Parecer técnico auditável de teste.",
        "boas_praticas_alertas": ["Alerta 1", "Alerta 2"],
        "itens_tabela": [
            {
                "candidate_id": 1,
                "numero_controle_pncp": "12345678000199-1-000001/2026",
                "title": "Edital de Computadores",
                "orgao_nome": "Ministério da Educação",
                "uf": "DF",
                "data_publicacao": "2026-07-01",
                "tipo_documento": "edital",
                "valor_estimado": 5000.0,
                "valor_unitario": 5000.0,
                "valor_total": 5000.0,
                "quantidade": 1,
                "unidade": "un",
                "semantic_similarity": 0.92,
                "triagem_resultado": "MATCH",
                "compatibilidade_referencia": "ALTA"
            }
        ],
        "evidencias_citacoes": [
            {
                "candidate_id": 1,
                "numero_controle_pncp": "12345678000199-1-000001/2026",
                "orgao_nome": "Ministério da Educação",
                "uf": "DF",
                "documento_nome": "EDITAL - 12345678000199-1-000001/2026",
                "trecho_citacao": "Desktop i7 32GB RAM",
                "justificativa_compatibilidade": "Atende a todas as especificações mínimas",
                "similaridade_pct": 92.0
            }
        ]
    }

    excel_bytes = service.gerar_planilha_excel(sample_data)
    wb = load_workbook(filename=io.BytesIO(excel_bytes.getvalue()))

    sheet_names = wb.sheetnames
    assert "Resumo & Estatísticas" in sheet_names
    assert "Detalhamento dos Preços" in sheet_names
    assert "Citações & Evidências" in sheet_names

    ws1 = wb["Resumo & Estatísticas"]
    assert "RELATÓRIO DE PESQUISA DE MERCADO" in str(ws1["A1"].value)

    ws2 = wb["Detalhamento dos Preços"]
    assert ws2.cell(row=2, column=1).value == "12345678000199-1-000001/2026"

    ws3 = wb["Citações & Evidências"]
    assert ws3.cell(row=2, column=4).value == "Desktop i7 32GB RAM"

def test_pdf_generation():
    service = ReportService()
    sample_data = {
        "workspace_id": "test-ws-123",
        "descricao_necessidade": "Aquisição de cadeiras ergonômicas",
        "data_geracao": "26/07/2026 02:30:00",
        "estatisticas": {
            "quantidade_amostras": 1,
            "media": 1200.0,
            "mediana": 1200.0,
            "percentil_25": 1200.0,
            "percentil_75": 1200.0,
            "desvio_padrao": 0.0,
            "minimo": 1200.0,
            "maximo": 1200.0,
            "referencia_recomendada": 1200.0,
            "metrica_referencia": "mediana"
        },
        "sintese_executiva": "Síntese PDF",
        "parecer_tecnico_auditavel": "Parecer PDF",
        "boas_praticas_alertas": ["Alerta PDF"],
        "itens_tabela": [],
        "evidencias_citacoes": []
    }

    pdf_bytes = service.gerar_relatorio_pdf(sample_data)
    pdf_content = pdf_bytes.getvalue()
    assert pdf_content.startswith(b"%PDF")


def test_default_report_omits_new_user_exclusions_but_explicit_sample_can_include_them():
    db = TestingSessionLocal()
    try:
        ws = Workspace(
            descricao_necessidade="Servidores",
            criterios_json=json.dumps({"objeto": "servidores"}),
            status="ready",
        )
        db.add(ws)
        db.flush()
        db.add_all(
            [
                WorkspaceCandidate(
                    workspace_id=ws.id,
                    numero_controle_pncp="sample-1",
                    title="Mantido",
                    valor_estimado=100.0,
                ),
                WorkspaceCandidate(
                    workspace_id=ws.id,
                    numero_controle_pncp="sample-2",
                    title="Excluído",
                    valor_estimado=200.0,
                ),
                WorkspaceCandidate(
                    workspace_id=ws.id,
                    numero_controle_pncp="sample-3",
                    title="Triagem histórica descartada",
                    triagem_resultado="DISCARD",
                    valor_estimado=300.0,
                ),
            ]
        )
        db.commit()
        kept, excluded, historical_discard = (
            db.query(WorkspaceCandidate)
            .filter(WorkspaceCandidate.workspace_id == ws.id)
            .order_by(WorkspaceCandidate.id.asc())
            .all()
        )
        CandidateDecisionService().set_user_disposition(
            db,
            ws.id,
            excluded.id,
            "excluded",
            "Fora do escopo confirmado",
            "user-1",
            "rev-1",
        )

        report_service = ReportService()
        default_sample = report_service.compilar_dados_candidatos(db, ws.id)
        assert [candidate.id for candidate in default_sample["candidatos"]] == [
            kept.id,
            historical_discard.id,
        ]

        explicit_sample = report_service.compilar_dados_candidatos(
            db, ws.id, candidate_ids=[excluded.id]
        )
        assert [candidate.id for candidate in explicit_sample["candidatos"]] == [excluded.id]

        frozen = CandidateDecisionService().freeze_report_sample(
            db, ws.id, [kept.id], referential_revision="rev-1"
        )
        kept.title = "Alterado depois do congelamento"
        kept.valor_estimado = 999.0
        db.commit()
        frozen_data = report_service.compilar_dados_candidatos(
            db, ws.id, frozen_report_id=frozen.id
        )
        assert frozen_data["itens_tabela"][0]["title"] == "Mantido"
        assert frozen_data["itens_tabela"][0]["valor_estimado"] == 100.0
    finally:
        db.close()

@patch("app.services.report_service.ReportService.gerar_sintese_maestro", new_callable=AsyncMock)
def test_report_endpoints(mock_sintese_fn):
    mock_sintese_fn.return_value = {
        "sintese_executiva": "Síntese de teste mock",
        "parecer_tecnico_auditavel": "Parecer de teste mock",
        "boas_praticas_alertas": ["Alerta mock"]
    }
    from main import app
    client = TestClient(app)
    db = TestingSessionLocal()
    try:
        # Create dummy workspace & candidates
        ws = Workspace(
            descricao_necessidade="Licenciamento de software antivírus corporativo",
            criterios_json=json.dumps({"objeto": "antivírus"}),
            status="ready"
        )
        db.add(ws)
        db.commit()
        db.refresh(ws)

        cand = WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp="99988877000100-1-000001/2026",
            title="Ata Antivírus",
            orgao_nome="Tribunal Regional Federal",
            uf="SP",
            valor_estimado=15000.0,
            semantic_similarity=0.88,
            triagem_resultado="MATCH",
            user_flag="applicable",
            analise_profunda_json=json.dumps({
                "escopo_contratado": "Solução antivírus endpoint por 12 meses",
                "valor_global_estimado": 15000.0,
                "compatibilidade_referencia": "ALTA",
                "itens_precificados": [{"descricao_item": "Licença Antivírus", "quantidade": 100, "valor_unitario": 150.0, "valor_total": 15000.0}]
            })
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)

        # 1. Test Preview Endpoint
        resp_prev = client.post(
            f"/api/workspace/{ws.id}/relatorio/preview",
            json={"metrica_referencia": "mediana"}
        )
        assert resp_prev.status_code == 200
        prev_data = resp_prev.json()
        assert prev_data["workspace_id"] == ws.id
        # Candidate-level estimated/deep-analysis values remain visible as
        # legacy context but are not valid Price Observation evidence.
        assert prev_data["estatisticas"]["referencia_recomendada"] == 0.0
        assert prev_data["legacy_candidate_values_excluded"] is True
        assert prev_data["legacy_candidate_values"][0]["eligible_for_statistics"] is False
        assert len(prev_data["itens_tabela"]) == 1

        # 2. Test Export Excel Endpoint
        resp_excel = client.post(
            f"/api/workspace/{ws.id}/relatorio/export",
            json={"format": "excel", "metrica_referencia": "mediana"}
        )
        assert resp_excel.status_code == 200
        assert "spreadsheetml" in resp_excel.headers["content-type"]
        assert len(resp_excel.content) > 1000

        # 3. Test Export PDF Endpoint
        resp_pdf = client.post(
            f"/api/workspace/{ws.id}/relatorio/export",
            json={"format": "pdf", "metrica_referencia": "mediana"}
        )
        assert resp_pdf.status_code == 200
        assert resp_pdf.headers["content-type"] == "application/pdf"
        assert resp_pdf.content.startswith(b"%PDF")

        # 4. Test Export JSON Endpoint
        resp_json = client.post(
            f"/api/workspace/{ws.id}/relatorio/export",
            json={"format": "json", "metrica_referencia": "mediana"}
        )
        assert resp_json.status_code == 200
        assert resp_json.headers["content-type"] == "application/json"
        json_out = resp_json.json()
        assert json_out["workspace_id"] == ws.id

    finally:
        db.close()
