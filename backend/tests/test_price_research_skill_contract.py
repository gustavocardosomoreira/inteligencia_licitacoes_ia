from pathlib import Path

SKILL = Path(__file__).parents[1] / "app" / "skills" / "pesquisa_precos_skill.md"


def test_price_research_skill_states_research_goal_evidence_and_stopping_contract():
    text = SKILL.read_text(encoding="utf-8")

    assert "## Research Goal" in text
    assert "## Evidence and success" in text
    assert "## Iteration and stopping" in text
    assert "5 observações" in text
    assert "3" in text and "mínimo" in text
    assert "fontes distintas" in text
    assert "lacuna material" in text
    assert "alvos pendentes" in text
    assert "sem cutoff fixo" in text
    assert "cardinalidade para o alvo correspondente" in text
    assert "substitui a meta normal" in text


def test_price_research_skill_moves_focus_without_reopening_satisfied_targets():
    text = SKILL.read_text(encoding="utf-8")

    assert "estado=satisfeito" in text
    assert "alvos pendentes" in text
    assert "reabra" in text
    assert "instrução explícita do usuário" in text


def test_price_research_skill_does_not_duplicate_a_procedural_tool_manual():
    text = SKILL.read_text(encoding="utf-8")

    assert "## 2. Domain Tool Catalog" not in text
    assert "Mandatory Document Reading Cascade" not in text
    assert "Cascade Logic" not in text
    assert "`ler_documento` → interpretação AGY → `registrar_observacao_preco`" not in text
    assert "1. Read all short documents" not in text


def test_price_research_skill_uses_preloaded_workspace_directory_without_relisting():
    text = SKILL.read_text(encoding="utf-8")

    assert "Workspace Directory" in text
    assert "Liste os candidatos disponíveis no workspace (`listar_candidatos`)" not in text


def test_price_research_skill_keeps_domain_integrity_without_removed_tools():
    text = SKILL.read_text(encoding="utf-8")

    assert "PriceObservation" in text
    assert "comparabilidade" in text
    assert "documento_lido" in text
    assert "identificadores reais dos trechos" in text
    assert "`extrair_especificacoes`" not in text
    assert "`comparar_itens`" not in text
    assert "`extrair_tabela_de_precos`" not in text
    assert "`comparar_candidato`" not in text
