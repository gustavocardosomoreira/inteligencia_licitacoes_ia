import pytest
import io
import json
from unittest.mock import patch, AsyncMock
from openpyxl import load_workbook
from fastapi.testclient import TestClient
from reportlab.platypus import Table as ReportLabTable

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.report_service import ReportService
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import PriceEvidenceService
from app.db.session import get_db
from app.workspace_core.referential import ReferentialRevisionService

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

def test_excel_generation_three_tabs():
    service = ReportService()
    sample_data = {
        "workspace_id": "test-ws-123",
        "descricao_necessidade": "Aquisição de computadores desktop de alto desempenho",
        "data_geracao": "26/07/2026 02:30:00",
        "research_quantity": 10.0,
        "estimated_total": 55000.0,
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
                "numero_item_original": "1",
                "descricao_item": "Desktop i7 32GB RAM",
                "quantidade": 1,
                "unidade": "un",
                "unidade_coletada": "un",
                "unidade_comparavel": "un",
                "preco_coletado": 5000.0,
                "preco_comparavel": 5000.0,
                "comparability_score": 92.0,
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
    assert "Citações & Evidências" not in sheet_names

    ws1 = wb["Resumo & Estatísticas"]
    assert "RELATÓRIO DE PESQUISA DE MERCADO" in str(ws1["A1"].value)
    assert ws1.cell(row=16, column=4).value == 10.0
    assert ws1.cell(row=17, column=4).value == 55000.0

    ws2 = wb["Detalhamento dos Preços"]
    assert ws2.cell(row=2, column=1).value == "12345678000199-1-000001/2026"
    assert ws2.cell(row=2, column=4).value == "1"
    assert ws2.cell(row=2, column=5).value == "Desktop i7 32GB RAM"
    assert ws2.cell(row=2, column=6).value == "un"
    assert ws2.cell(row=2, column=7).value == "un"
    assert ws2.cell(row=2, column=9).value == 5000.0
    assert ws2.cell(row=2, column=10).value == 5000.0
    assert ws2.cell(row=2, column=11).value == 92.0
    assert ws2.cell(row=4, column=1).value == "REFERÊNCIAS E NOTAS"
    assert "Desktop i7 32GB RAM" in ws2.cell(row=5, column=1).value


def test_excel_price_evidence_is_split_into_three_methodological_sections():
    service = ReportService()
    base_item = {
        "numero_controle_pncp": "123/2026",
        "title": "Objeto",
        "orgao_nome": "Órgão",
        "uf": "RJ",
        "data_publicacao": "2026-09-01",
        "tipo_documento": "ata",
        "quantidade": 1,
        "unidade": "UN",
        "unidade_coletada": "UN",
        "unidade_comparavel": "UN",
        "numero_item_original": "1",
        "descricao_item": "Objeto",
        "comparability_score": 95.0,
        "primary_sample": True,
    }
    report = {
        "descricao_necessidade": "Objeto de teste",
        "data_geracao": "20/09/2026",
        "estatisticas": {},
        "sintese_executiva": "",
        "parecer_tecnico_auditavel": "",
        "itens_tabela": [
            {
                **base_item,
                "methodological_group": "same_basis",
                "price_basis_relation": "same_basis",
                "valor_unitario": 100.0,
                "preco_coletado": 100.0,
                "preco_comparavel": 100.0,
            },
            {
                **base_item,
                "methodological_group": "derived_from_global",
                "price_basis_relation": "derived_from_global",
                "valor_total": 1200.0,
                "transformation_source_value": 1200.0,
                "transformed_value": 100.0,
                "preco_coletado": 1200.0,
                "preco_comparavel": 100.0,
                "unidade_coletada": "global",
                "unidade_comparavel": "mês",
                "transformation_formula": "1200 / 12",
                "transformation_rationale": "12 meses evidenciados",
                "transformation_divisors": [{"value": 12}],
                "price_basis_transformation": {
                    "statistical_admission_state": "automatic"
                },
            },
            {
                **base_item,
                "methodological_group": "converted_basis",
                "price_basis_relation": "converted_basis",
                "valor_unitario": 500.0,
                "transformation_source_value": 500.0,
                "transformed_value": 5.0,
                "preco_coletado": 500.0,
                "preco_comparavel": 5.0,
                "unidade_coletada": "caixa",
                "unidade_comparavel": "unidade",
                "transformation_formula": "500 / 100",
                "transformation_rationale": "caixa com 100 unidades",
                "transformation_divisors": [{"value": 100}],
                "price_basis_transformation": {
                    "statistical_admission_state": "accepted"
                },
            },
        ],
        "evidencias_citacoes": [],
    }

    excel_bytes = service.gerar_planilha_excel(report)
    workbook = load_workbook(filename=io.BytesIO(excel_bytes.getvalue()), data_only=False)
    detail = workbook["Detalhamento dos Preços"]

    assert detail.cell(row=1, column=1).value == "PREÇOS NA MESMA BASE"
    assert detail.cell(row=5, column=1).value == "PREÇOS CALCULADOS A PARTIR DO VALOR GLOBAL"
    assert detail.cell(row=9, column=1).value == "PREÇOS CONVERTIDOS PARA A BASE DE COMPARAÇÃO"
    assert detail.cell(row=7, column=6).value == "global"
    assert detail.cell(row=7, column=7).value == "mês"
    assert detail.cell(row=7, column=9).value == 1200.0
    assert detail.cell(row=7, column=10).value == "=I7/12"
    assert detail.cell(row=11, column=6).value == "caixa"
    assert detail.cell(row=11, column=7).value == "unidade"
    assert detail.cell(row=11, column=9).value == 500.0
    assert detail.cell(row=11, column=10).value == "=I11/100"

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


def test_pdf_price_table_does_not_truncate_after_fifteen_rows():
    service = ReportService()
    rows = [
        {
            "numero_controle_pncp": f"PNCP-{index:02d}",
            "orgao_nome": "Órgão",
            "numero_item_original": str(index),
            "descricao_item": f"Item {index}",
            "unidade": "UN",
            "unidade_coletada": "UN",
            "unidade_comparavel": "UN",
            "preco_coletado": float(index),
            "preco_comparavel": float(index),
            "comparability_score": 90.0,
            "methodological_group": "same_basis",
            "price_basis_relation": "same_basis",
        }
        for index in range(1, 17)
    ]
    report = {
        "descricao_necessidade": "Objeto",
        "data_geracao": "20/09/2026",
        "estatisticas": {
            "quantidade_amostras": 5,
            "media": 3.0,
            "mediana": 3.0,
            "percentil_25": 2.0,
            "percentil_75": 4.0,
            "desvio_padrao": 1.0,
            "referencia_recomendada": 3.0,
            "metrica_referencia": "mediana",
        },
        "sintese_executiva": "",
        "parecer_tecnico_auditavel": "",
        "boas_praticas_alertas": [],
        "itens_tabela": rows,
    }
    table_row_counts = []

    def capturing_table(data, *args, **kwargs):
        table_row_counts.append(len(data))
        return ReportLabTable(data, *args, **kwargs)

    with patch("app.services.report_service.Table", side_effect=capturing_table):
        pdf_bytes = service.gerar_relatorio_pdf(report)

    assert pdf_bytes.getvalue().startswith(b"%PDF")
    assert 17 in table_row_counts  # header + all 16 evidence rows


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
                    title="Outro candidato",
                    valor_estimado=300.0,
                ),
            ]
        )
        db.commit()
        kept, excluded, other_candidate = (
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

        ws.criterios_json = json.dumps({
            "entry_reference": {
                "comparison_scope": "integrated_scope",
                "unidade": "UN",
                "quantidade": 1,
            }
        })
        target_key = "rev-1:scope"
        ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
            db, ws.id, "rev-1", actor="test",
        )

        evidence = PriceEvidenceService()
        for candidate, value in (
            (kept, 100.0),
            (excluded, 200.0),
            (other_candidate, 300.0),
        ):
            observation = evidence.create_observation(
                db,
                ws.id,
                candidate.id,
                source_identity=f"source-{candidate.id}",
                item_key="1",
                description=candidate.title,
                unit="UN",
                unit_price=value,
                evidence_quote=f"{candidate.title}: R$ {value:.2f}",
                verification_state="verified",
            )
            evidence.assess_comparability(
                db,
                ws.id,
                observation.id,
                referential_revision="rev-1",
                score=95,
                rationale="Mesmo objeto e unidade.",
                reference_target_key=target_key,
            )

        report_service = ReportService(price_evidence_service=evidence)
        default_sample = report_service.compilar_dados_candidatos(
            db, ws.id, reference_target_key=target_key,
        )
        assert [candidate.id for candidate in default_sample["candidatos"]] == [
            kept.id,
            other_candidate.id,
        ]

        explicit_sample = report_service.compilar_dados_candidatos(
            db, ws.id, candidate_ids=[excluded.id], reference_target_key=target_key,
        )
        assert [candidate.id for candidate in explicit_sample["candidatos"]] == [excluded.id]

        frozen = CandidateDecisionService().freeze_report_sample(
            db, ws.id, [kept.id], referential_revision="rev-1"
        )
        with pytest.raises(ValueError, match="congelado de preços não encontrado"):
            report_service.compilar_dados_candidatos(
                db, ws.id, frozen_report_id=frozen.id
            )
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
            criterios_json=json.dumps({
                "entry_reference": {
                    "comparison_scope": "integrated_scope",
                    "unidade": "UN",
                    "quantidade": 100,
                }
            }),
            status="ready"
        )
        db.add(ws)
        db.commit()
        db.refresh(ws)
        target_key = "rev-report-test:scope"
        ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
            db, ws.id, "rev-report-test", actor="test",
        )

        cand = WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp="99988877000100-1-000001/2026",
            title="Ata Antivírus",
            orgao_nome="Tribunal Regional Federal",
            uf="SP",
            valor_estimado=15000.0,
            semantic_similarity=0.88,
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

        evidence = PriceEvidenceService()
        observation = evidence.create_observation(
            db,
            ws.id,
            cand.id,
            source_identity="pncp-report-test",
            source_reference="pncp-report-test/item/1",
            item_key="1",
            description="Licença Antivírus",
            quantity=100,
            unit="UN",
            unit_price=150.0,
            total_price=15000.0,
            evidence_quote="100 licenças de antivírus por R$ 150,00 cada.",
            evidence_page=1,
            verification_state="verified",
        )
        evidence.assess_comparability(
            db,
            ws.id,
            observation.id,
            referential_revision="rev-report-test",
            score=95,
            rationale="Item e unidade compatíveis com a necessidade.",
            reference_target_key=target_key,
        )

        # 1. Test Preview Endpoint
        resp_prev = client.post(
            f"/api/workspace/{ws.id}/relatorio/preview",
            json={"metrica_referencia": "mediana", "reference_target_key": target_key}
        )
        assert resp_prev.status_code == 200
        prev_data = resp_prev.json()
        assert prev_data["workspace_id"] == ws.id
        assert prev_data["estatisticas"]["referencia_recomendada"] == 150.0
        assert "legacy_candidate_values_excluded" not in prev_data
        assert "legacy_candidate_values" not in prev_data
        assert len(prev_data["itens_tabela"]) == 1
        assert prev_data["itens_tabela"][0]["preco_coletado"] == 150.0
        assert prev_data["itens_tabela"][0]["preco_comparavel"] == 150.0

        # 2. Test Export Excel Endpoint
        resp_excel = client.post(
            f"/api/workspace/{ws.id}/relatorio/export",
            json={"format": "excel", "metrica_referencia": "mediana",
                  "reference_target_key": target_key}
        )
        assert resp_excel.status_code == 200
        assert "spreadsheetml" in resp_excel.headers["content-type"]
        assert len(resp_excel.content) > 1000

        # 3. Test Export PDF Endpoint
        resp_pdf = client.post(
            f"/api/workspace/{ws.id}/relatorio/export",
            json={"format": "pdf", "metrica_referencia": "mediana",
                  "reference_target_key": target_key}
        )
        assert resp_pdf.status_code == 200
        assert resp_pdf.headers["content-type"] == "application/pdf"
        assert resp_pdf.content.startswith(b"%PDF")

        # 4. Test Export JSON Endpoint
        resp_json = client.post(
            f"/api/workspace/{ws.id}/relatorio/export",
            json={"format": "json", "metrica_referencia": "mediana",
                  "reference_target_key": target_key}
        )
        assert resp_json.status_code == 200
        assert resp_json.headers["content-type"] == "application/json"
        json_out = resp_json.json()
        assert json_out["workspace_id"] == ws.id

    finally:
        db.close()
