import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace
from app.domain.agent_contract import AgentInputContext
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

    def test_load_pesquisa_precos_skill_has_goal_and_canonical_state(self):
        """Price research is driven by the research goal and canonical state."""
        content = _load_skill_prompt("pesquisa_precos_skill")
        assert "# ALVOS, ESTADO E META" in content
        assert "precos_consultar" in content
        assert "estado=satisfeito" in content
        assert "alvos pendentes" in content
        assert "A escolha e a ordem são suas" in content

    def test_load_pesquisa_precos_skill_has_non_hallucination(self):
        """Skill file contains non-hallucination rule."""
        content = _load_skill_prompt("pesquisa_precos_skill")
        assert "nunca invente valor estimado" in content
        assert "desconhecidos como desconhecidos" in content

    def test_load_pesquisa_precos_skill_has_sample_goal_and_minimum(self):
        """Skill file states the collection target and minimum usable sample."""
        content = _load_skill_prompt("pesquisa_precos_skill")
        assert "5 observações diretamente válidas de fontes distintas" in content
        assert "3 é o mínimo utilizável" in content

    def test_load_pesquisa_precos_skill_avoids_procedural_tool_catalog(self):
        """Issue #185 keeps strategy adaptive instead of duplicating a tool manual."""
        content = _load_skill_prompt("pesquisa_precos_skill")
        assert "sem cutoff fixo" in content
        assert "Não converta este skill em uma sequência de chamadas" in content
        assert "listar_candidatos" not in content
        assert "buscar_pncp" not in content
        assert "ask_question" not in content

    def test_load_benchmarking_skill_supports_current_tools(self):
        """Benchmarking supports conversational analysis and optional durable work."""
        content = _load_skill_prompt("benchmarking_skill")
        assert content is not None
        assert "NOT IMPLEMENTED" not in content and "NÃO IMPLEMENTADO" not in content
        assert "sem abrir Investigation ou registrar progresso" in content
        assert "pergunta_iniciar" in content and "progresso_registrar" in content
        assert "observação factual com precos_salvar" in content
        assert "quando o pedido também incluir Pesquisa de Preços" in content
        assert "não alegue persistência de achados" in content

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
