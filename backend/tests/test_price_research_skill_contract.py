from pathlib import Path

SKILL = Path(__file__).parents[1] / "app" / "skills" / "pesquisa_precos_skill.md"


def test_price_research_skill_states_research_goal_evidence_and_stopping_contract():
    text = SKILL.read_text(encoding="utf-8")

    assert "# ALVOS, ESTADO E META" in text
    assert "# EVIDÊNCIA, COMPARABILIDADE E BASE DE PREÇO" in text
    assert "# ESTRATÉGIA E ENCERRAMENTO" in text
    assert "5 observações" in text
    assert "3" in text and "mínimo" in text
    assert "fontes distintas" in text
    assert "lacuna material" in text
    assert "alvos pendentes" in text
    assert "sem cutoff fixo" in text
    assert "quantidade explicitamente pedida" in text
    assert "substitui a meta para o alvo correspondente" in text


def test_price_research_skill_moves_focus_without_reopening_satisfied_targets():
    text = SKILL.read_text(encoding="utf-8")

    assert "estado=satisfeito" in text
    assert "alvos pendentes" in text
    assert "reabra" in text
    assert "pedido explícito" in text


def test_price_research_skill_does_not_duplicate_a_procedural_tool_manual():
    text = SKILL.read_text(encoding="utf-8")

    assert "## 2. Domain Tool Catalog" not in text
    assert "Mandatory Document Reading Cascade" not in text
    assert "Cascade Logic" not in text
    assert "`ler_documento` → interpretação AGY → `registrar_observacao_preco`" not in text
    assert "1. Read all short documents" not in text


def test_price_research_skill_uses_snapshot_and_reads_additional_details():
    text = SKILL.read_text(encoding="utf-8")

    assert "alvos e condições confirmadas além da projeção" in text
    assert "Workspace Directory" not in text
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


def test_price_research_skill_requires_distinct_valid_sources_and_evidence_before_stopping():
    text = SKILL.read_text(encoding="utf-8")

    assert "dados.alvos[].validas, fontes_distintas, meta e estado" in text
    assert "menos fontes válidas distintas do que a meta explicitamente pedida" in text
    assert "páginas disponíveis via continuação" in text
    assert "Não peça confirmação genérica para continuar uma pesquisa já autorizada" in text
    assert "impedimento concreto documentado, decisão necessária do usuário ou esgotamento" in text
    assert "Preencha data_preco quando comprovada e cite o trecho" in text
    assert "mantenha-a desconhecida se não comprovada" in text
    assert "peças incluídas ou cobradas à parte" in text
    assert "todos os operandos documentais de eventual conversão" in text
