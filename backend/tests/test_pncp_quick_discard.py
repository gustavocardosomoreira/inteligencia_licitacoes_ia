import json
import pytest
from unittest.mock import MagicMock
from app.schemas.pncp_discard import AvaliacaoItem, AvaliacaoLoteResponse
from app.services.pncp_quick_discard import (
    PNCPQuickDiscard,
    QuickDiscardResult,
    QuickDiscardReport,
)

class MockLLM:
    def chat(self, messages):
        content = messages[1]["content"]
        import re
        cand_blocks = re.findall(r'--- Candidato ID (\d+) ---', content)
        evals = []
        if cand_blocks:
            for cid_str in cand_blocks:
                cid = int(cid_str)
                if "Medicamentos" in content and cid == 2:
                    evals.append({"candidate_id": cid, "reason": "Medicamentos não são notebooks", "confidence": "high", "is_irrelevant": True})
                elif "Canetas" in content:
                    evals.append({"candidate_id": cid, "reason": "Canetas não batem", "confidence": "medium", "is_irrelevant": True})
                else:
                    evals.append({"candidate_id": cid, "reason": "OK", "confidence": "high", "is_irrelevant": False})
            return json.dumps({"avaliacoes": evals})
        return json.dumps({"avaliacoes": [{"candidate_id": 1, "reason": "OK", "confidence": "high", "is_irrelevant": False}]})

class TestPNCPQuickDiscard:
    def test_empty_candidates(self):
        """Test with no candidates."""
        discard = PNCPQuickDiscard(llm=MockLLM())
        report = discard.analisar_rapido([], {})
        assert report.total_analisados == 0
        assert report.descartados == 0
        assert report.mantidos == 0

    def test_mixed_candidates(self):
        """Test with mix of relevant and irrelevant candidates."""
        discard = PNCPQuickDiscard(llm=MockLLM())
        candidates = [
            {"id": 1, "title": "Notebook Dell Inspiron", "descricao": "Laptop corporativo"},
            {"id": 2, "title": "Medicamentos Hospitalares", "descricao": "Amoxicilina"},
            {"id": 3, "title": "Monitor LG 24\"", "descricao": "Monitor LED Full HD"},
        ]
        report = discard.analisar_rapido(candidates, {"tipo_objeto": "notebook"})
        assert report.total_analisados == 3
        assert report.descartados == 1  # The Medicamentos one should be discarded
        
    def test_report_structure(self):
        qd = PNCPQuickDiscard(llm=MagicMock())
        qd.avaliar_lote_llm = MagicMock(return_value=[
            AvaliacaoItem(candidate_id=1, reason="Foo", confidence="high", is_irrelevant=True),
            AvaliacaoItem(candidate_id=2, reason="Foo", confidence="high", is_irrelevant=True)
        ])
        
        cands = [{"id": 1}, {"id": 2}]
        res = qd.analisar_rapido(cands, {})
        assert res.total_analisados == 2
        assert res.descartados == 2
        assert len(res.razoes_comuns) == 1
        assert res.razoes_comuns[0] == "Foo"

    def test_prompt_injection(self):
        llm = MagicMock()
        qd = PNCPQuickDiscard(llm=llm)
        
        # Simulando chat
        llm.chat.return_value = '{"avaliacoes": [{"candidate_id": 1, "is_irrelevant": false, "confidence": "high", "reason": "test"}]}'
        
        candidate = {
            "id": 1,
            "title": "Title",
            "descricao": "Desc",
            "itens_pncp": [{"id": 1, "name": "Item A"}]
        }
        criterios = {"tipo_objeto": "Serviço"}
        
        qd.avaliar_lote_llm([candidate], criterios)
        
        prompt = llm.chat.call_args[0][0][1]["content"]
        assert "Atenção: Trata-se de SERVIÇO" in prompt
        assert "Item A" in prompt

    def test_schema_reason_first_ordering(self):
        """Verifica se o schema Pydantic declara a propriedade 'reason' antes de 'is_irrelevant'."""
        from app.schemas.pncp_discard import AvaliacaoItem, AvaliacaoLoteResponse
        
        schema = AvaliacaoItem.model_json_schema()
        properties = list(schema["properties"].keys())
        
        assert "candidate_id" in properties
        assert "reason" in properties
        assert "confidence" in properties
        assert "is_irrelevant" in properties
        
        # Enforce that 'reason' appears before 'is_irrelevant'
        idx_reason = properties.index("reason")
        idx_is_irrelevant = properties.index("is_irrelevant")
        assert idx_reason < idx_is_irrelevant, f"'reason' ({idx_reason}) must come before 'is_irrelevant' ({idx_is_irrelevant})"

    def test_set_diff_reconciliation_completo(self):
        """Todos os IDs solicitados retornaram sem omissão."""
        from app.schemas.pncp_discard import AvaliacaoItem
        from app.services.pncp_quick_discard import reconciliar_resultados_lote

        requested = [1, 2, 3]
        returned = [
            AvaliacaoItem(candidate_id=1, reason="A", confidence="high", is_irrelevant=True),
            AvaliacaoItem(candidate_id=2, reason="B", confidence="medium", is_irrelevant=False),
            AvaliacaoItem(candidate_id=3, reason="C", confidence="high", is_irrelevant=True),
        ]
        
        reconciled = reconciliar_resultados_lote(requested, returned)
        assert len(reconciled) == 3
        assert [r.candidate_id for r in reconciled] == [1, 2, 3]
        assert reconciled[0].is_irrelevant is True
        assert reconciled[1].is_irrelevant is False

    def test_set_diff_reconciliation_com_omissoes(self):
        """LLM omitiu 2 IDs (de 5 solicitados). Os 2 faltantes devem receber Fail-Open."""
        from app.schemas.pncp_discard import AvaliacaoItem
        from app.services.pncp_quick_discard import reconciliar_resultados_lote

        requested = [10, 20, 30, 40, 50]
        returned = [
            AvaliacaoItem(candidate_id=10, reason="OK", confidence="high", is_irrelevant=True),
            AvaliacaoItem(candidate_id=30, reason="OK", confidence="high", is_irrelevant=True),
            AvaliacaoItem(candidate_id=50, reason="OK", confidence="high", is_irrelevant=True),
        ]
        
        reconciled = reconciliar_resultados_lote(requested, returned)
        assert len(reconciled) == 5
        by_id = {r.candidate_id: r for r in reconciled}
        
        assert by_id[10].is_irrelevant is True
        assert by_id[30].is_irrelevant is True
        assert by_id[50].is_irrelevant is True
        
        # Omissões 20 e 40
        assert by_id[20].is_irrelevant is False
        assert "Fail-Open" in by_id[20].reason
        assert by_id[20].confidence == "low"
        
        assert by_id[40].is_irrelevant is False
        assert "Fail-Open" in by_id[40].reason
        assert by_id[40].confidence == "low"

    def test_set_diff_reconciliation_com_alucinacoes(self):
        """LLM retornou um ID 999 que não foi solicitado."""
        from app.schemas.pncp_discard import AvaliacaoItem
        from app.services.pncp_quick_discard import reconciliar_resultados_lote

        requested = [1, 2]
        returned = [
            AvaliacaoItem(candidate_id=1, reason="A", confidence="high", is_irrelevant=True),
            AvaliacaoItem(candidate_id=999, reason="Alucinado", confidence="high", is_irrelevant=True),
        ]
        
        reconciled = reconciliar_resultados_lote(requested, returned)
        assert len(reconciled) == 2
        by_id = {r.candidate_id: r for r in reconciled}
        assert 999 not in by_id
        assert 1 in by_id
        assert 2 in by_id
        assert by_id[2].is_irrelevant is False
        assert "Fail-Open" in by_id[2].reason

    def test_defense_in_depth_preserves_standard_discard(self):
        """Itens claramente irrelevantes sem palavras de exceção continuam descartados."""
        from app.schemas.pncp_discard import AvaliacaoItem
        from app.services.pncp_quick_discard import aplicar_defesa_em_profundidade

        candidates = [{"id": 1, "title": "Medicamentos Hospitalares", "descricao": "Amoxicilina"}]
        evals = [AvaliacaoItem(candidate_id=1, reason="Medicamentos", confidence="high", is_irrelevant=True)]
        
        result = aplicar_defesa_em_profundidade(candidates, evals)
        assert len(result) == 1
        assert result[0].is_irrelevant is True

    def test_defense_in_depth_overrides_non_descript_item(self):
        """Item com descrição genérica ('Serviço') é salvo da exclusão."""
        from app.schemas.pncp_discard import AvaliacaoItem
        from app.services.pncp_quick_discard import aplicar_defesa_em_profundidade

        candidates = [{"id": 2, "title": "Serviço", "descricao": ""}]
        evals = [AvaliacaoItem(candidate_id=2, reason="LLM achou irrelevante", confidence="high", is_irrelevant=True)]
        
        result = aplicar_defesa_em_profundidade(candidates, evals)
        assert len(result) == 1
        assert result[0].is_irrelevant is False
        assert "[DEFESA EM PROFUNDIDADE" in result[0].reason

    def test_defense_in_depth_overrides_engineering_vocabulary(self):
        """Termos como 'serviço técnico especializado' ou 'engenharia' não podem ser descartados."""
        from app.schemas.pncp_discard import AvaliacaoItem
        from app.services.pncp_quick_discard import aplicar_defesa_em_profundidade

        candidates = [{"id": 3, "title": "Contratação de engenharia", "descricao": "Serviço técnico especializado de reforma"}]
        evals = [AvaliacaoItem(candidate_id=3, reason="LLM descartou", confidence="high", is_irrelevant=True)]
        
        result = aplicar_defesa_em_profundidade(candidates, evals)
        assert len(result) == 1
        assert result[0].is_irrelevant is False
        assert "[DEFESA EM PROFUNDIDADE" in result[0].reason

    def test_avaliar_lote_llm_batch_15_happy_path(self):
        """Avaliação em lote de até 15 candidatos em 1 única chamada LLM."""
        llm = MagicMock()
        # Mock do retorno com 15 itens
        evals_mock = [
            {"candidate_id": i, "reason": f"Justificativa item {i}", "confidence": "high", "is_irrelevant": (i % 2 == 0)}
            for i in range(1, 16)
        ]
        llm.chat.return_value = json.dumps({"avaliacoes": evals_mock})
        
        qd = PNCPQuickDiscard(llm=llm)
        candidates = [{"id": i, "title": f"Item {i}", "descricao": f"Desc {i}"} for i in range(1, 16)]
        criterios = {"tipo_objeto": "Bem"}
        
        results = qd.avaliar_lote_llm(candidates, criterios)
        
        assert len(results) == 15
        assert llm.chat.call_count == 1
        assert results[0].candidate_id == 1
        assert results[0].is_irrelevant is False
        assert results[1].candidate_id == 2
        assert results[1].is_irrelevant is True

    def test_avaliar_lote_llm_enforces_max_15(self):
        """Rejeita ou fatia lotes maiores que 15."""
        qd = PNCPQuickDiscard(llm=MagicMock())
        cands_16 = [{"id": i} for i in range(1, 17)]
        with pytest.raises(ValueError, match="máximo de 15"):
            qd.avaliar_lote_llm(cands_16, {})

    def test_avaliar_lote_llm_handles_partial_and_defense(self):
        """Testa integração completa: LLM omite 1 item e tenta descartar 1 item genérico."""
        llm = MagicMock()
        # Envia 3 itens, LLM devolve 2 (omite item 3) e descarta item 2 ('Serviço')
        evals_mock = [
            {"candidate_id": 1, "reason": "Medicamentos", "confidence": "high", "is_irrelevant": True},
            {"candidate_id": 2, "reason": "Achei irrelevante", "confidence": "high", "is_irrelevant": True},
        ]
        llm.chat.return_value = json.dumps({"avaliacoes": evals_mock})
        
        qd = PNCPQuickDiscard(llm=llm)
        candidates = [
            {"id": 1, "title": "Medicamentos", "descricao": "Amoxicilina"},
            {"id": 2, "title": "Serviço", "descricao": ""},  # Hard exception
            {"id": 3, "title": "Notebook", "descricao": "Core i7"}  # LLM omitiu
        ]
        
        results = qd.avaliar_lote_llm(candidates, {"tipo_objeto": "notebook"})
        assert len(results) == 3
        by_id = {r.candidate_id: r for r in results}
        
        # Item 1: Descartado normalmente
        assert by_id[1].is_irrelevant is True
        # Item 2: Salvo por Defesa em Profundidade
        assert by_id[2].is_irrelevant is False
        assert "[DEFESA EM PROFUNDIDADE" in by_id[2].reason
        # Item 3: Salvo por Fail-Open de Omissão
        assert by_id[3].is_irrelevant is False
        assert "Fail-Open" in by_id[3].reason

    def test_window_state_idempotency(self):
        """Garante que requisições concorrentes na mesma janela em estado FETCHING não duplicam chamadas LLM."""
        from app.services.pncp_quick_discard import PNCPQuickDiscardWindowDispatcher
        
        llm = MagicMock()
        evals_mock = [{"candidate_id": 1, "reason": "OK", "confidence": "high", "is_irrelevant": False}]
        llm.chat.return_value = json.dumps({"avaliacoes": evals_mock})
        
        qd = PNCPQuickDiscard(llm=llm)
        dispatcher = PNCPQuickDiscardWindowDispatcher(quick_discard=qd)
        
        # Simula estado FETCHING manualmente
        dispatcher._window_states["ws_123:0"] = "FETCHING"
        
        db_mock = MagicMock()
        res = dispatcher.obter_ou_avaliar_janela(workspace_id="ws_123", db=db_mock, start_idx=0, batch_size=15)
        
        assert res["status"] == "FETCHING"
        assert llm.chat.call_count == 0  # Não chamou LLM novamente!

    def test_obter_ou_avaliar_janela_evaluates_and_persists_db(self):
        """Avalia janela de candidatos e persiste triagem_resultado no banco."""
        from app.services.pncp_quick_discard import PNCPQuickDiscardWindowDispatcher
        from app.db.workspace_models import Workspace, WorkspaceCandidate
        
        llm = MagicMock()
        evals_mock = [
            {"candidate_id": 1, "reason": "Irrelevante", "confidence": "high", "is_irrelevant": True},
            {"candidate_id": 2, "reason": "OK", "confidence": "high", "is_irrelevant": False}
        ]
        llm.chat.return_value = json.dumps({"avaliacoes": evals_mock})
        
        qd = PNCPQuickDiscard(llm=llm)
        dispatcher = PNCPQuickDiscardWindowDispatcher(quick_discard=qd)
        
        # Mock de DB e candidatos
        db_mock = MagicMock()
        cand1 = MagicMock(id=1, title="Medicamento", description="Desc", triagem_resultado=None)
        cand2 = MagicMock(id=2, title="Notebook", description="Desc", triagem_resultado=None)
        
        ws_mock = MagicMock(id="ws_test", criterios_json='{"tipo_objeto": "Bem"}')
        db_mock.query.return_value.filter_by.return_value.first.return_value = ws_mock
        db_mock.query.return_value.filter_by.return_value.order_by.return_value.offset.return_value.limit.return_value.all.return_value = [cand1, cand2]
        
        res = dispatcher.obter_ou_avaliar_janela(workspace_id="ws_test", db=db_mock, start_idx=0, batch_size=15)
        
        assert res["status"] == "COMPLETED"
        assert cand1.triagem_resultado == "DISCARD"
        assert cand2.triagem_resultado == "KEEP"
        assert db_mock.commit.call_count >= 1

    def test_lazy_window_prefetch_trigger_at_threshold(self):
        """Ao consultar o 14º item (índice 13/14), dispara o prefetch da janela 15-29."""
        from app.services.pncp_quick_discard import PNCPQuickDiscardWindowDispatcher
        
        llm = MagicMock()
        evals_mock = [{"candidate_id": i, "reason": "OK", "confidence": "high", "is_irrelevant": False} for i in range(1, 31)]
        llm.chat.return_value = json.dumps({"avaliacoes": evals_mock})
        
        qd = PNCPQuickDiscard(llm=llm)
        dispatcher = PNCPQuickDiscardWindowDispatcher(quick_discard=qd)
        
        db_mock = MagicMock()
        ws_mock = MagicMock(id="ws_test", criterios_json='{"tipo_objeto": "Bem"}')
        db_mock.query.return_value.filter_by.return_value.first.return_value = ws_mock
        
        # Janela 0 já avaliada
        cands_w0 = [MagicMock(id=i, title=f"Item {i}", description="", triagem_resultado="KEEP") for i in range(1, 16)]
        # Janela 15 não avaliada
        cands_w15 = [MagicMock(id=i, title=f"Item {i}", description="", triagem_resultado=None) for i in range(16, 31)]
        
        def mock_query_slice(start, limit):
            if start == 0:
                return cands_w0
            return cands_w15
            
        db_mock.query.return_value.filter_by.return_value.order_by.return_value.offset.return_value.limit.return_value.all.side_effect = [
            cands_w0, # Primeira consulta
            cands_w15 # Prefetch da próxima janela
        ]
        
        # Consulta no índice 13 (gatilho de prefetch da próxima janela)
        res = dispatcher.obter_ou_avaliar_janela(workspace_id="ws_test", db=db_mock, start_idx=13, batch_size=15, trigger_prefetch=True)
        
        assert res["status"] == "COMPLETED"
        assert dispatcher.is_window_completed("ws_test", 15) or dispatcher.is_window_fetching("ws_test", 15)