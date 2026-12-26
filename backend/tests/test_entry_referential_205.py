from types import SimpleNamespace

from app.entry_preparation.proposal import validate_entry_proposal


def proposal(mode="benchmarking"):
    return {
        "schema_version": 1,
        "modo_operacao": mode,
        "titulo_workspace": "Aquisição",
        "objeto": "Aquisição de equipamentos.",
        "fontes": [],
        "itens": [{
            "item_key": "item-1",
            "numero": "1",
            "descricao": "Monitor de 27 polegadas",
            "unidade": None,
            "quantidade": None,
        }],
        "intencao_inicial": None,
        "termos_busca": ["monitor 27 polegadas"],
        "lacunas": [],
    }


def test_imported_table_keeps_documentary_gaps():
    preparation = SimpleNamespace(
        mode="pesquisa_precos", sources=[], item_table=SimpleNamespace(source_id="table")
    )
    payload = proposal("pesquisa_precos")
    payload["lacunas"] = ["O objeto diverge entre o edital e o TR."]
    result = validate_entry_proposal(preparation, payload)
    assert "O objeto diverge entre o edital e o TR." in result["lacunas"]
