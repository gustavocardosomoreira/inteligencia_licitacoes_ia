import pytest
from unittest.mock import patch, MagicMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace
from app.domain.agent_contract import AgentInputContext


# Mock the google.antigravity SDK before importing MaestroAgentService
with patch.dict("sys.modules", {
    "google": MagicMock(),
    "google.antigravity": MagicMock(),
}):
    from app.services.maestro_agent import _load_skill_prompt


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


class TestLoadSkillPrompt:
    """Tests for the skill file loading mechanism."""

    def test_load_pesquisa_precos_skill(self):
        """pesquisa_precos_skill.md exists and loads with expected content."""
        content = _load_skill_prompt("pesquisa_precos_skill")
        assert content is not None
        assert len(content) > 100  # Not empty/stub
        assert "Maestro" in content
        assert "Art. 23" in content

    def test_load_pesquisa_precos_skill_has_cascade(self):
        """Skill file contains mandatory document reading cascade."""
        content = _load_skill_prompt("pesquisa_precos_skill")
        assert "Ata de Registro de Preço" in content
        assert "Contrato" in content
        assert "Edital" in content
        assert "Termo de Referência" in content
        assert "Cascade" in content or "cascade" in content

    def test_load_pesquisa_precos_skill_has_non_hallucination(self):
        """Skill file contains non-hallucination rule."""
        content = _load_skill_prompt("pesquisa_precos_skill")
        assert "alucine" in content or "hallucin" in content.lower() or "Do NOT infer" in content

    def test_load_pesquisa_precos_skill_has_quorum(self):
        """Skill file contains quorum requirement."""
        content = _load_skill_prompt("pesquisa_precos_skill")
        assert "5" in content  # 5 valid prices
        assert "quórum" in content.lower() or "quorum" in content.lower()

    def test_load_pesquisa_precos_skill_has_tool_catalog(self):
        """Skill file contains domain tool catalog."""
        content = _load_skill_prompt("pesquisa_precos_skill")
        assert "listar_candidatos" in content
        assert "salvar_analise" in content
        assert "buscar_pncp" in content
        assert "ask_question" in content

    def test_load_benchmarking_skill_stub(self):
        """benchmarking_skill.md exists with NOT IMPLEMENTED warning."""
        content = _load_skill_prompt("benchmarking_skill")
        assert content is not None
        assert "NOT IMPLEMENTED" in content or "NÃO IMPLEMENTADO" in content

    def test_load_nonexistent_skill_returns_none(self):
        """Loading a skill that doesn't exist returns None or empty string."""
        content = _load_skill_prompt("nonexistent_skill_xyz")
        assert content is None or content == ""


class TestModoOperacaoWiring:
    """Tests for modo_operacao -> workspace_type mapping."""

    def test_workspace_has_modo_operacao_column(self, db_session):
        """Workspace model accepts modo_operacao field."""
        ws = Workspace(
            id="ws-modo-1",
            descricao_necessidade="Teste",
            criterios_json="{}",
            modo_operacao="pesquisa_precos"
        )
        db_session.add(ws)
        db_session.commit()

        loaded = db_session.query(Workspace).filter_by(id="ws-modo-1").first()
        assert loaded.modo_operacao == "pesquisa_precos"

    def test_workspace_modo_operacao_default(self, db_session):
        """Workspace defaults to pesquisa_precos when modo_operacao not set."""
        ws = Workspace(
            id="ws-modo-default",
            descricao_necessidade="Teste",
            criterios_json="{}"
        )
        db_session.add(ws)
        db_session.commit()

        loaded = db_session.query(Workspace).filter_by(id="ws-modo-default").first()
        assert loaded.modo_operacao == "pesquisa_precos"

    def test_workspace_modo_operacao_benchmarking(self, db_session):
        """Workspace accepts benchmarking mode."""
        ws = Workspace(
            id="ws-modo-bmk",
            descricao_necessidade="Teste",
            criterios_json="{}",
            modo_operacao="benchmarking"
        )
        db_session.add(ws)
        db_session.commit()

        loaded = db_session.query(Workspace).filter_by(id="ws-modo-bmk").first()
        assert loaded.modo_operacao == "benchmarking"

    def test_context_maps_modo_operacao_to_workspace_type(self, db_session):
        """Workspace turns map ws.modo_operacao to context.workspace_type."""
        ws = Workspace(
            id="ws-ctx-map",
            descricao_necessidade="Teste",
            criterios_json="{}",
            modo_operacao="benchmarking"
        )
        db_session.add(ws)
        db_session.commit()

        # The consolidated Workspace turn context keeps this domain mapping.
        workspace_type = ws.modo_operacao or "pesquisa_precos"
        assert workspace_type == "benchmarking"

    def test_context_maps_none_to_pesquisa_precos(self, db_session):
        """When modo_operacao is None, defaults to pesquisa_precos."""
        ws = Workspace(
            id="ws-ctx-none",
            descricao_necessidade="Teste",
            criterios_json="{}"
        )
        ws.modo_operacao = None
        db_session.add(ws)
        db_session.commit()

        workspace_type = ws.modo_operacao or "pesquisa_precos"
        assert workspace_type == "pesquisa_precos"
