from copy import deepcopy

import pytest

from app.workspace_core.referential import ReferentialRevisionService
from tests.test_referential_participation_204 import boundary, confirm, read


def test_benchmark_revision_can_edit_unknown_unit_and_keep_it_across_modes(boundary):
    client, root = boundary
    assert client.patch(root + "/capability", json={"modo_operacao": "benchmarking"}).status_code == 200
    base = read(client, root, "/referential-revisions")[-1]
    rows = deepcopy(base["criterios"]["entry_reference"]["itens"])
    rows[0].update(unidade=None, quantidade=None, descricao="Descrição revisada")
    response = confirm(client, root, base, rows, "unknown-unit")
    assert response.status_code == 200, response.text
    assert client.patch(root + "/capability", json={"modo_operacao": "pesquisa_precos"}).status_code == 200
    current = read(client, root, "/entry-reference")
    assert current["entry_reference"]["itens"][0]["unidade"] is None
    assert current["entry_reference"]["itens"][0]["descricao"] == "Descrição revisada"


def test_comparison_requires_a_confirmed_item_unit_but_preserves_legacy_scope():
    with pytest.raises(ValueError, match="unidade"):
        ReferentialRevisionService.require_comparison_basis({"kind": "item", "unit": None})
    ReferentialRevisionService.require_comparison_basis({"kind": "item", "unit": "UN"})
    ReferentialRevisionService.require_comparison_basis({"kind": "integrated_scope", "unit": None})


def test_maestro_context_reports_unitless_item_as_blocked():
    import json

    from app.db.workspace_models import ResearchReferentialRevision, Workspace
    from app.domain.maestro_acervo import reference_item_id
    from app.services.workspace_context_service import WorkspaceContextService
    from tests.test_workspace_integration_wiring import _database, _NoopProcurement

    criteria = json.dumps({"entry_reference": {"itens": [{
        "item_key": "monitor", "numero": "1", "descricao": "Monitor",
        "unidade": None, "quantidade": None, "incluir_na_pesquisa": True,
    }]}})
    with _database() as db:
        workspace = Workspace(id="snapshot-unitless", descricao_necessidade="Monitores",
                              criterios_json=criteria, active_referential_revision="rev",
                              modo_operacao="pesquisa_precos")
        db.add(workspace)
        db.add(ResearchReferentialRevision(
            workspace_id=workspace.id, revision_id="rev", sequence=1,
            descricao_necessidade="Monitores", criterios_json=criteria, confirmed_by="test",
        ))
        db.commit()
        service = WorkspaceContextService(procurement_acquisition=_NoopProcurement())
        ref = reference_item_id(workspace.id, "rev:item:1")
        snapshot = service.build_maestro_turn_snapshot(
            db, workspace.id, message="Pesquise preços", price_collection_goals={ref: 5},
        )
        progress = snapshot["progress"]["active_price_research"]
        assert snapshot["referential"]["targets"][0]["unit"] is None
        assert progress["targets"] == [{
            "id": ref, "status": "blocked", "valid_sources": 0, "goal": 5,
            "blockers": ["Confirme a unidade do item no referencial antes de comparar preços."],
        }]
