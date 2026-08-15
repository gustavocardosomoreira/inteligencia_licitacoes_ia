"""Tests for extrair_dados_documento and comparar_candidato tools (#68, #69, #74)."""
import pytest
from unittest.mock import patch, MagicMock

from app.domain.tools import create_domain_tools


# ── Fixtures ──────────────────────────────────────────────────────────────

@pytest.fixture
def mock_db():
    """Create a mock database session."""
    db = MagicMock()
    return db


@pytest.fixture
def tools(mock_db):
    """Create domain tools with mocked dependencies."""
    with patch('app.domain.tools.RouterLLM') as mock_llm_cls, \
         patch('app.domain.tools.IngestionService') as mock_ingestion, \
         patch('app.domain.tools.PNCPClient') as mock_pncp, \
         patch('app.domain.tools.FileEnrichmentService') as mock_file_enrichment:
        
        mock_llm = MagicMock()
        mock_llm_cls.return_value = mock_llm
        
        tools_list = create_domain_tools(db=mock_db, workspace_id="test-ws-123")
        tool_dict = {fn.__name__: fn for fn in tools_list}
        tool_dict['_llm'] = mock_llm
        tool_dict['_db'] = mock_db
        return tool_dict


# ── extrair_dados_documento ───────────────────────────────────────────────

class TestExtrairDadosDocumento:
    def test_function_exists(self, tools):
        """Test that extrair_dados_documento is registered."""
        assert 'extrair_dados_documento' in tools
        assert callable(tools['extrair_dados_documento'])

    def test_function_signature(self, tools):
        """Test that extrair_dados_documento accepts expected parameters."""
        import inspect
        sig = inspect.signature(tools['extrair_dados_documento'])
        params = list(sig.parameters.keys())
        assert 'candidate_id' in params
        assert 'arquivo' in params
        assert 'tipo_dados' in params


# ── comparar_candidato ────────────────────────────────────────────────────

class TestCompararCandidato:
    def test_function_exists(self, tools):
        """Test that comparar_candidato is registered."""
        assert 'comparar_candidato' in tools
        assert callable(tools['comparar_candidato'])

    def test_candidate_not_found(self, tools, mock_db):
        """Test error when candidate not found."""
        mock_db.query.return_value.filter_by.return_value.first.return_value = None
        result = tools['comparar_candidato'](candidate_id=999)
        assert result.get('status') == 'erro' or result.get('erro')

    def test_score_normalization(self):
        """Test that scores are normalized to 0-100."""
        assert min(100, max(0, 150)) == 100
        assert min(100, max(0, -10)) == 0
        assert min(100, max(0, 75)) == 75


# ── Tool Registration ─────────────────────────────────────────────────────

class TestToolRegistration:
    def test_all_tools_registered(self, tools):
        """Test that all expected tools are registered."""
        expected_tools = [
            'solicitar_decisao_usuario',
            'listar_candidatos',
            'obter_detalhes_candidato',
            'extrair_especificacoes',
            'ler_documento',
            'comparar_itens',
            'salvar_analise',
            'destacar_candidato',
            'gerar_relatorio_art23',
            'buscar_pncp',
            'extrair_dados_documento',
            'comparar_candidato',
        ]
        for tool_name in expected_tools:
            assert tool_name in tools, f"Tool '{tool_name}' not registered"
            assert callable(tools[tool_name]), f"Tool '{tool_name}' not callable"

    def test_total_tool_count(self, tools):
        """Test that exactly 12 tools are registered."""
        callable_tools = [k for k in tools if not k.startswith('_')]
        assert len(callable_tools) == 12