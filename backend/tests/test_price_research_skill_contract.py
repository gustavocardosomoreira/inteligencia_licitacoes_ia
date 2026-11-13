from pathlib import Path

SKILL = Path(__file__).parents[1] / "app" / "skills" / "pesquisa_precos_skill.md"


def test_price_research_skill_exposes_canonical_price_evidence_sequence():
    text = SKILL.read_text(encoding="utf-8")

    assert "- `registrar_observacao_preco`" in text
    assert "- `consultar_pesquisa_precos`" in text
    assert "- `registrar_comparabilidade_preco`" in text
    assert "`salvar_analise` não cria `PriceObservation`" in text
    assert (
        "`ler_documento` → interpretação AGY → `registrar_observacao_preco` → "
        "`registrar_comparabilidade_preco` → "
        "`gerar_relatorio_art23`"
    ) in text


def test_price_research_skill_uses_preloaded_workspace_directory_without_relisting():
    text = SKILL.read_text(encoding="utf-8")

    assert "O Workspace Directory completo já está no contexto do turno" in text
    assert "Liste os candidatos disponíveis no workspace (`listar_candidatos`)" not in text


def test_price_research_skill_stops_automatic_expansion_at_target_sample():
    text = SKILL.read_text(encoding="utf-8")

    assert "Ao atingir 5 observações diretamente válidas de fontes distintas" in text
    assert "encerre a expansão automática" in text


def test_price_research_skill_does_not_reference_removed_domain_tools():
    text = SKILL.read_text(encoding="utf-8")

    assert "`extrair_especificacoes`" not in text
    assert "`comparar_itens`" not in text
    assert "`ler_documento`" in text
    assert "`registrar_comparabilidade_preco`" in text
    assert "`extrair_tabela_de_precos`" not in text
    assert "`comparar_candidato`" not in text
