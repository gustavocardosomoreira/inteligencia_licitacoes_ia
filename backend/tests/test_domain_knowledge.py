import os
import pytest

SKILLS_DIR = os.path.join(os.path.dirname(__file__), "..", "app", "skills")

def test_pesquisa_precos_skill_domain_rules():
    skill_path = os.path.join(SKILLS_DIR, "pesquisa_precos_skill.md")
    assert os.path.exists(skill_path)
    with open(skill_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Check key domain rules present in prompt
    assert "Classificação de Objetos" in content or "Bem Simples" in content
    assert "SINAPI" in content or "EMOP" in content
    assert "90%" in content or "70%" in content or "Espectro de Similaridade" in content
    assert "dirigido" in content or "Dirigido" in content
    assert "Estrutura de Preços" in content or "Locação" in content or "Aquisição" in content

def test_analisar_escopo_skill_domain_rules():
    skill_path = os.path.join(SKILLS_DIR, "analisar_escopo.md")
    assert os.path.exists(skill_path)
    with open(skill_path, "r", encoding="utf-8") as f:
        content = f.read()

    assert "Escopo" in content or "escopo" in content
    assert "Inclusões" in content or "Exclusões" in content
