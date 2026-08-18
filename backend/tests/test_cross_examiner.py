import pytest
from unittest.mock import MagicMock
from app.services.cross_examiner import CrossExaminerSubagent
from app.db.workspace_models import WorkspaceCandidate

def test_cross_examiner_happy_path():
    db_mock = MagicMock()
    llm_mock = MagicMock()
    
    cand_a = MagicMock(id=1, title="A", extracoes_json='[{"item": 1}]')
    cand_b = MagicMock(id=2, title="B", extracoes_json='[{"item": 2}]')
    
    query_mock = MagicMock()
    filter_mock = MagicMock()
    db_mock.query.return_value = query_mock
    query_mock.filter_by.return_value = filter_mock
    filter_mock.first.side_effect = [cand_a, cand_b]
    
    llm_mock.chat.return_value = '''
    {
      "candidato_a": { "id": 1, "title": "A" },
      "candidato_b": { "id": 2, "title": "B" },
      "comparacao": {
         "score_similaridade": 85,
         "analise_precos": "ok",
         "diferencas_chaves": "nenhuma",
         "justificativa_score": "ok"
      }
    }
    '''
    
    agent = CrossExaminerSubagent(db_mock, llm=llm_mock)
    res = agent.comparar_pares(1, 2, {"tipo_objeto": "Bem"})
    
    assert res["status"] == "sucesso", res.get("erro", "Unknown error")
    assert res["comparacao"]["score_similaridade"] == 85
    assert "AVALIE ITEM A ITEM" in llm_mock.chat.call_args[0][0][1]["content"]

def test_cross_examiner_not_found():
    db_mock = MagicMock()
    db_mock.query().filter_by().first.return_value = None
    
    agent = CrossExaminerSubagent(db_mock)
    res = agent.comparar_pares(1, 2)
    assert res["status"] == "erro"

def test_cross_examiner_invalid_json():
    db_mock = MagicMock()
    llm_mock = MagicMock()
    
    cand_a = MagicMock(id=1, title="A", extracoes_json='[{"item": 1}]')
    cand_b = MagicMock(id=2, title="B", extracoes_json='[{"item": 2}]')
    query_mock = MagicMock()
    filter_mock = MagicMock()
    db_mock.query.return_value = query_mock
    query_mock.filter_by.return_value = filter_mock
    filter_mock.first.side_effect = [cand_a, cand_b]
    
    llm_mock.chat.return_value = "invalid json"
    
    agent = CrossExaminerSubagent(db_mock, llm=llm_mock)
    res = agent.comparar_pares(1, 2)
    assert res["status"] == "erro"
    assert "Erro na análise LLM" in res["erro"]
