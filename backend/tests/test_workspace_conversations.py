import json
import logging
import os
import shutil
import uuid
from importlib import import_module
from pathlib import Path
from unittest.mock import MagicMock, patch
from app.domain.agent_contract import AgentEvent, AgentEventType

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Query, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.workspace_endpoints import get_workspace_core
from app.db.session import Base, get_db
from app.domain.models import ContratacaoPNCP
from app.services.conversation_lease import acquire_workspace_lease
from app.workspace_core import (
    ConversationCases,
    ExecutionContext,
    PermitAllAuthorizationPolicy,
    WorkspaceCoreService,
)
from tests.conversation_fakes import AllowConversationDeletionRetention


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    yield session
    session.close()


@pytest.fixture
def client(db_session):
    ingestion = MagicMock()
    ingestion.buscar_lista_contratacoes.return_value = [
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000001/2026",
            orgao_nome="Prefeitura de SP",
            title="Aquisição de Água",
            description="Fornecimento de água mineral 20L",
            valorTotalEstimado=50000.0,
            data_publicacao_pncp="2026-01-01",
            modalidade_id=1,
            uf="SP",
        )
    ]
    service = WorkspaceCoreService(ingestion_service=ingestion)

    def override_get_db():
        yield db_session

    def override_get_service():
        return service

    from main import app

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_workspace_core] = override_get_service
    yield TestClient(app)
    app.dependency_overrides.clear()


def create_workspace(client):
    response = client.post(
        "/api/workspace",
        json={
            "descricao_necessidade": "Água mineral",
            "criterios": {"objeto": "água mineral"},
            "max_pncp_results": 10,
        },
    )
    assert response.status_code == 200
    return response.json()["id"]


def test_conversation_resources_are_durable_and_titles_are_validated(client):
    workspace_id = create_workspace(client)

    listed = client.get(f"/api/workspace/{workspace_id}/conversations")
    assert listed.status_code == 200
    default = listed.json()[0]
    assert default["title"] == "Conversa Principal"
    assert default["workspace_id"] == workspace_id

    created = client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": "  Pesquisa homologados  "},
    )
    assert created.status_code == 201
    conversation = created.json()
    assert conversation["title"] == "Pesquisa homologados"
    assert conversation["id"] != default["id"]
    assert "sdk_conversation_id" not in conversation

    invalid = client.patch(
        f"/api/workspace/{workspace_id}/conversations/{conversation['id']}",
        json={"title": "   "},
    )
    assert invalid.status_code == 422

    renamed = client.patch(
        f"/api/workspace/{workspace_id}/conversations/{conversation['id']}",
        json={"title": "Pesquisa concluída"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Pesquisa concluída"

    listed_again = client.get(f"/api/workspace/{workspace_id}/conversations")
    assert [item["title"] for item in listed_again.json()] == [
        "Conversa Principal",
        "Pesquisa concluída",
    ]


def _send(client, workspace_id, conversation_id, message):
    async def agent_stream(context, **kwargs):
        assert context.metadata["conversation_id"] == conversation_id
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "Resposta"})
    with patch("app.services.maestro_agent.MaestroAgentService") as agent:
        agent.return_value.stream_run = agent_stream
        response = client.post(f"/api/workspace/{workspace_id}/chat/stream", json={
            "conversation_id": conversation_id, "client_message_id": uuid.uuid4().hex, "message": message,
        })
    assert response.status_code == 200


def test_non_default_chat_and_identity_are_isolated_per_conversation(client, db_session):
    from app.db.workspace_models import Workspace, WorkspaceConversation
    workspace_id = create_workspace(client)
    first = client.get(f"/api/workspace/{workspace_id}/conversations").json()[0]
    second = client.post(f"/api/workspace/{workspace_id}/conversations", json={"title": "Outra"}).json()
    core = WorkspaceCoreService()
    assert core.save_agent_runtime_identity(db_session, workspace_id, "b" * 32, second["id"])
    _send(client, workspace_id, second["id"], "Mensagem isolada")
    isolated = client.get(f"/api/workspace/{workspace_id}/conversations/{second['id']}/chat").json()
    assert [m["content"] for m in isolated["messages"]] == ["Mensagem isolada", "Resposta"]
    assert "sdk_conversation_id" not in isolated
    first_history = client.get(f"/api/workspace/{workspace_id}/conversations/{first['id']}/chat").json()
    assert first_history == {"conversation_id": first["id"], "messages": []}
    assert db_session.get(WorkspaceConversation, first["id"]).sdk_conversation_id is None
    assert db_session.get(Workspace, workspace_id).sdk_conversation_id is None


def test_delete_cascades_selected_chat_preserves_workspace_and_returns_replacement(
    client,
):
    workspace_id = create_workspace(client)
    candidates_before = client.get(f"/api/workspace/{workspace_id}/candidates").json()
    created = client.post(
        f"/api/workspace/{workspace_id}/conversations", json={"title": "Excluir"}
    ).json()
    _send(client, workspace_id, created["id"], "Apagar apenas isto")

    deleted = client.delete(
        f"/api/workspace/{workspace_id}/conversations/{created['id']}"
    )
    assert deleted.status_code == 200
    body = deleted.json()
    assert body["deleted_conversation_id"] == created["id"]
    assert body["replacement_conversation"]["id"] != created["id"]

    assert client.get(
        f"/api/workspace/{workspace_id}/conversations/{created['id']}/chat"
    ).status_code == 404
    workspace = client.get(f"/api/workspace/{workspace_id}")
    assert workspace.status_code == 200
    assert workspace.json()["id"] == workspace_id
    assert client.get(f"/api/workspace/{workspace_id}/candidates").json() == candidates_before


def test_delete_cascades_conversation_owned_rows_without_touching_workspace_data(
    db_session,
):
    workspace_models = import_module("app.db.workspace_models")
    Workspace = workspace_models.Workspace
    WorkspaceChat = workspace_models.WorkspaceChat
    WorkspaceCandidate = workspace_models.WorkspaceCandidate
    WorkspaceTurn = getattr(workspace_models, "WorkspaceTurn", None)
    WorkspaceTurnActivity = getattr(workspace_models, "WorkspaceTurnActivity", None)

    workspace = Workspace(
        id="workspace-cascade",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    candidate = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp="00000000000191-1-000001/2026",
        title="Candidato preservado",
        description="Permanece no workspace",
        uf="SP",
    )
    db_session.add_all([workspace, candidate])
    db_session.commit()

    service = WorkspaceCoreService()
    service._default_conversation_storage_path = (
        lambda workspace_id: str(
            Path(__file__).resolve().parents[1] / ".pytest-tmp" / workspace_id
        )
    )
    default = service.ensure_initial_conversation(db_session, workspace.id)
    conversation = service.create_conversation(db_session, workspace.id, "Excluir")
    db_session.add(
        WorkspaceChat(
            workspace_id=workspace.id,
            conversation_id=conversation.id,
            role="user",
            content="Mensagem temporária",
        )
    )

    turn_id = None
    if WorkspaceTurn is not None and WorkspaceTurnActivity is not None:
        turn = WorkspaceTurn(
            id="turn-delete-cascade",
            workspace_id=workspace.id,
            conversation_id=conversation.id,
            outcome_status="completed",
        )
        db_session.add(turn)
        db_session.flush()
        db_session.add(
            WorkspaceTurnActivity(
                workspace_id=workspace.id,
                conversation_id=conversation.id,
                turn_id=turn.id,
                sequence=1,
                step_id="step-1",
                event_type="message",
                status="complete",
                summary="Atividade temporária",
                metadata_json="{}",
            )
        )
        turn_id = turn.id
    db_session.commit()

    result = service.delete_conversation(db_session, workspace.id, conversation.id)

    assert result["deleted_conversation_id"] == conversation.id
    assert (
        db_session.query(WorkspaceChat)
        .filter_by(workspace_id=workspace.id, conversation_id=conversation.id)
        .count()
        == 0
    )
    if WorkspaceTurn is not None and WorkspaceTurnActivity is not None:
        assert db_session.query(WorkspaceTurn).filter_by(id=turn_id).one_or_none() is None
        assert (
            db_session.query(WorkspaceTurnActivity)
            .filter_by(conversation_id=conversation.id)
            .count()
            == 0
        )
    assert default.id != conversation.id
    assert (
        db_session.query(WorkspaceCandidate).filter_by(workspace_id=workspace.id).count()
        == 1
    )


def test_delete_removes_only_selected_agy_storage_target(db_session):
    from app.db.workspace_models import Workspace

    workspace = Workspace(
        id="workspace-storage",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    db_session.add(workspace)
    db_session.commit()
    storage_root = (
        Path(__file__).resolve().parents[1]
        / ".pytest-tmp"
        / f"issue92-storage-{uuid.uuid4().hex}"
        / workspace.id
    )
    storage_root.mkdir(parents=True)
    service = WorkspaceCoreService()
    service._default_conversation_storage_path = lambda _workspace_id: str(storage_root)
    default = service.ensure_initial_conversation(db_session, workspace.id)
    db_session.commit()
    other = service.create_conversation(db_session, workspace.id, "Outra")
    selected_target = Path(other.sdk_storage_path)
    selected_target.mkdir(parents=True)
    (selected_target / "trajectory.json").write_text("private", encoding="utf-8")
    (storage_root / "keep.txt").write_text("keep", encoding="utf-8")

    try:
        result = service.delete_conversation(db_session, workspace.id, other.id)

        assert result["deleted_conversation_id"] == other.id
        assert selected_target.exists() is not service._can_pin_directory_fd()
        assert (storage_root / "keep.txt").read_text(encoding="utf-8") == "keep"
    finally:
        shutil.rmtree(storage_root.parent, ignore_errors=True)


def test_delete_removes_dedicated_storage_for_default_conversation_with_siblings(
    db_session,
):
    from app.db.workspace_models import Workspace

    workspace = Workspace(
        id="workspace-default-storage",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    db_session.add(workspace)
    db_session.commit()
    storage_root = (
        Path(__file__).resolve().parents[1]
        / ".pytest-tmp"
        / f"issue92-default-storage-{uuid.uuid4().hex}"
        / workspace.id
    )
    storage_root.mkdir(parents=True)
    service = WorkspaceCoreService()
    service._default_conversation_storage_path = lambda _workspace_id: str(storage_root)
    default = service.ensure_initial_conversation(db_session, workspace.id)
    other = service.create_conversation(db_session, workspace.id, "Outra")
    default_target = Path(service._conversation_storage_path(workspace.id, default.id))
    default.sdk_storage_path = str(default_target)
    db_session.commit()
    default_target.mkdir(parents=True)
    (default_target / "trajectory.json").write_text("default", encoding="utf-8")
    (storage_root / "keep.txt").write_text("keep", encoding="utf-8")

    try:
        result = service.delete_conversation(db_session, workspace.id, default.id)

        assert result["deleted_conversation_id"] == default.id
        assert result["replacement_conversation"].id == other.id
        assert default_target.exists() is not service._can_pin_directory_fd()
        assert (storage_root / "keep.txt").read_text(encoding="utf-8") == "keep"
    finally:
        shutil.rmtree(storage_root.parent, ignore_errors=True)


def test_deleting_final_conversation_creates_empty_default(client):
    workspace_id = create_workspace(client)
    default = client.get(f"/api/workspace/{workspace_id}/conversations").json()[0]
    _send(client, workspace_id, default["id"], "Histórico anterior")

    deleted = client.delete(
        f"/api/workspace/{workspace_id}/conversations/{default['id']}"
    )
    assert deleted.status_code == 200
    replacement = deleted.json()["replacement_conversation"]
    assert replacement["id"] != default["id"]
    assert replacement["title"] == "Conversa Principal"
    assert client.get(f"/api/workspace/{workspace_id}/conversations").json() == [
        replacement
    ]
    assert client.get(f"/api/workspace/{workspace_id}/conversations/{replacement['id']}/chat").json()["messages"] == []


def test_conversation_rename_rejects_titles_over_the_public_limit(client):
    workspace_id = create_workspace(client)
    created = client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": "Renomear"},
    ).json()

    too_long = client.patch(
        f"/api/workspace/{workspace_id}/conversations/{created['id']}",
        json={"title": "x" * 121},
    )

    assert too_long.status_code == 422


def test_service_rejects_delete_when_conversation_lease_is_active(db_session):
    from app.db.workspace_models import Workspace, WorkspaceConversation

    workspace = Workspace(
        id="workspace-lease",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({}),
    )
    db_session.add(workspace)
    db_session.commit()
    conversation = WorkspaceConversation(
        id="conversation-lease",
        workspace_id=workspace.id,
        title="Conversa Principal",
    )
    db_session.add(conversation)
    db_session.commit()

    service = WorkspaceCoreService()
    cases = ConversationCases(
        service,
        PermitAllAuthorizationPolicy(),
        AllowConversationDeletionRetention(),
    )
    context = ExecutionContext.http(workspace.id)
    lease = acquire_workspace_lease(
        cases, context, db_session, workspace.id, conversation.id
    )
    try:
        with pytest.raises(ValueError, match="turno ativo"):
            service.delete_conversation(db_session, workspace.id, conversation.id)
    finally:
        service.release_conversation_lease(db_session, workspace.id, lease.token, conversation.id)


def test_lease_acquisition_rechecks_that_the_conversation_still_exists(db_session):
    """A turn cannot acquire a lease for a conversation deleted after endpoint lookup."""
    from app.db.workspace_models import Workspace, WorkspaceConversation

    workspace = Workspace(
        id="workspace-lease-recheck",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({}),
    )
    conversation = WorkspaceConversation(
        id="conversation-lease-recheck",
        workspace_id=workspace.id,
        title="Conversa Principal",
    )
    db_session.add_all([workspace, conversation])
    db_session.commit()

    service = WorkspaceCoreService()
    service.delete_conversation(db_session, workspace.id, conversation.id)

    assert not service.acquire_conversation_lease(
        db_session,
        workspace.id,
        "late-turn",
        conversation.id,
    )


def test_delete_preflight_and_lease_acquisition_serialize_on_conversation_row(
    db_session, monkeypatch
):
    from app.db.workspace_models import Workspace, WorkspaceConversation

    workspace = Workspace(
        id="workspace-lease-row-lock",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({}),
    )
    conversation = WorkspaceConversation(
        id="conversation-lease-row-lock",
        workspace_id=workspace.id,
        title="Conversa Principal",
    )
    db_session.add_all([workspace, conversation])
    db_session.commit()

    locked_entities = []
    original_with_for_update = Query.with_for_update

    def recording_with_for_update(query, *args, **kwargs):
        locked_entities.extend(
            description.get("entity") for description in query.column_descriptions
        )
        return original_with_for_update(query, *args, **kwargs)

    monkeypatch.setattr(Query, "with_for_update", recording_with_for_update)
    service = WorkspaceCoreService()

    service.prepare_conversation_deletion(db_session, workspace.id, conversation.id)
    assert WorkspaceConversation in locked_entities
    db_session.rollback()

    locked_entities.clear()
    assert service.acquire_conversation_lease(
        db_session,
        workspace.id,
        "turn-row-lock",
        conversation.id,
    )
    assert WorkspaceConversation in locked_entities

    locked_entities.clear()
    assert service.renew_conversation_lease(
        db_session,
        workspace.id,
        "turn-row-lock",
        conversation_id=conversation.id,
    )
    assert WorkspaceConversation in locked_entities


def test_delete_cleans_legacy_root_agy_files_preserves_artifacts_and_siblings(
    db_session,
):
    from app.db.workspace_models import Workspace

    workspace = Workspace(
        id="workspace-legacy-storage",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    db_session.add(workspace)
    db_session.commit()
    storage_root = (
        Path(__file__).resolve().parents[1]
        / ".pytest-tmp"
        / f"issue92-legacy-storage-{uuid.uuid4().hex}"
        / workspace.id
    )
    storage_root.mkdir(parents=True)
    service = WorkspaceCoreService()
    service._default_conversation_storage_path = lambda _workspace_id: str(storage_root)
    default = service.ensure_initial_conversation(db_session, workspace.id)
    other = service.create_conversation(db_session, workspace.id, "Outra")

    # Simulate legacy conversation storage directly at the root
    default.sdk_storage_path = str(storage_root)
    db_session.commit()

    (storage_root / "trajectory.json").write_text("default trajectory", encoding="utf-8")
    (storage_root / ".system_generated").mkdir()
    (storage_root / ".system_generated" / "transcripts.jsonl").write_text("logs", encoding="utf-8")
    (storage_root / "keep_artifact.md").write_text("keep this user artifact", encoding="utf-8")

    # Simulate other conversation's storage
    other_dir = storage_root / other.id
    other_dir.mkdir()
    (other_dir / "trajectory.json").write_text("other trajectory", encoding="utf-8")

    try:
        result = service.delete_conversation(db_session, workspace.id, default.id)

        assert result["deleted_conversation_id"] == default.id
        assert (storage_root / "trajectory.json").exists() is not service._can_pin_directory_fd()
        assert (storage_root / ".system_generated").exists() is not service._can_pin_directory_fd()

        # Must preserve artifacts and sibling storage
        assert (storage_root / "keep_artifact.md").read_text(encoding="utf-8") == "keep this user artifact"
        assert (other_dir / "trajectory.json").read_text(encoding="utf-8") == "other trajectory"
    finally:
        shutil.rmtree(storage_root.parent, ignore_errors=True)

def test_delete_refuses_path_traversal_foreign_paths(db_session):
    from app.db.workspace_models import Workspace

    workspace = Workspace(
        id="workspace-traversal",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    db_session.add(workspace)
    db_session.commit()

    service = WorkspaceCoreService()
    storage_root = Path(__file__).resolve().parents[1] / ".pytest-tmp" / f"safe-root-{uuid.uuid4().hex}" / workspace.id
    storage_root.mkdir(parents=True)
    service._default_conversation_storage_path = lambda _workspace_id: str(storage_root)

    default = service.ensure_initial_conversation(db_session, workspace.id)
    other = service.create_conversation(db_session, workspace.id, "Malicious")
    
    # Set a malicious foreign path
    foreign_path = storage_root.parent / "foreign_dir"
    foreign_path.mkdir(parents=True)
    (foreign_path / "sensitive.txt").write_text("do not delete", encoding="utf-8")
    
    other.sdk_storage_path = str(foreign_path)
    db_session.commit()

    try:
        service.delete_conversation(db_session, workspace.id, other.id)
        # Should refuse to delete the foreign path
        assert (foreign_path / "sensitive.txt").exists()
    finally:
        shutil.rmtree(storage_root.parent, ignore_errors=True)
def test_delete_final_conversation_preserves_workspace_data_and_replacement_storage(
    db_session,
):
    from app.db.workspace_models import Workspace

    workspace = Workspace(
        id="workspace-final-legacy-storage",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    db_session.add(workspace)
    db_session.commit()
    storage_root = (
        Path(__file__).resolve().parents[1]
        / ".pytest-tmp"
        / f"issue92-final-legacy-storage-{uuid.uuid4().hex}"
        / workspace.id
    )
    storage_root.mkdir(parents=True)
    service = WorkspaceCoreService()
    service._default_conversation_storage_path = lambda _workspace_id: str(storage_root)
    
    # Ensure there is only ONE conversation, acting as default, stored at root
    default = service.ensure_initial_conversation(db_session, workspace.id)
    default.sdk_storage_path = str(storage_root)
    db_session.commit()

    (storage_root / "trajectory.json").write_text("default trajectory", encoding="utf-8")
    (storage_root / "keep_artifact.md").write_text("keep this user artifact", encoding="utf-8")

    try:
        result = service.delete_conversation(db_session, workspace.id, default.id)

        # New replacement was generated
        replacement = result["replacement_conversation"]

        # Make sure the replacement storage path was NOT deleted
        assert (storage_root / "trajectory.json").exists() is not service._can_pin_directory_fd()
        assert (storage_root / "keep_artifact.md").exists()
        assert storage_root.exists()
    finally:
        shutil.rmtree(storage_root.parent, ignore_errors=True)

def test_delete_cleans_up_symlinks_safely_without_traversal(db_session):
    from app.db.workspace_models import Workspace

    workspace = Workspace(
        id="workspace-symlink-storage",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    db_session.add(workspace)
    db_session.commit()

    tmp_parent = Path(__file__).resolve().parents[1] / ".pytest-tmp" / f"issue92-symlink-{uuid.uuid4().hex}"
    storage_root = tmp_parent / workspace.id
    storage_root.mkdir(parents=True)
    
    outside_dir = tmp_parent / "outside_dir"
    outside_dir.mkdir(parents=True)
    (outside_dir / "safe.txt").write_text("must survive", encoding="utf-8")

    service = WorkspaceCoreService()
    service._default_conversation_storage_path = lambda _workspace_id: str(storage_root)

    default = service.ensure_initial_conversation(db_session, workspace.id)
    default.sdk_storage_path = str(storage_root)
    db_session.commit()

    scratch_link = storage_root / ".scratch"
    if hasattr(os, 'symlink'):
        try:
            os.symlink(str(outside_dir), str(scratch_link), target_is_directory=True)
        except OSError:
            pytest.skip("Symlink creation not permitted")
    else:
        pytest.skip("Symlinks not supported")
        
    try:
        service.delete_conversation(db_session, workspace.id, default.id)
        
        assert scratch_link.exists() is not service._can_pin_directory_fd()
        assert outside_dir.exists()
        assert (outside_dir / "safe.txt").exists()
    finally:
        shutil.rmtree(tmp_parent, ignore_errors=True)
def test_delete_conversation_with_symlink_storage_path(db_session):
    from app.db.workspace_models import Workspace

    workspace = Workspace(
        id="workspace-symlink-storage-path",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    db_session.add(workspace)
    db_session.commit()

    tmp_parent = Path(__file__).resolve().parents[1] / ".pytest-tmp" / f"issue92-symlink-path-{uuid.uuid4().hex}"
    
    # We create a valid workspace root
    workspace_root = tmp_parent / workspace.id
    workspace_root.mkdir(parents=True)

    outside_dir = tmp_parent / "outside_dir"
    outside_dir.mkdir(parents=True)
    (outside_dir / "safe.txt").write_text("must survive", encoding="utf-8")

    service = WorkspaceCoreService()
    service._default_conversation_storage_path = lambda _workspace_id: str(workspace_root)

    default = service.ensure_initial_conversation(db_session, workspace.id)

    # Symlink storage path pointing outside
    symlink_path = workspace_root / "conversation_symlink"
    if hasattr(os, 'symlink'):
        try:
            os.symlink(str(outside_dir), str(symlink_path), target_is_directory=True)
        except OSError:
            pytest.skip("Symlink creation not permitted")
    else:
        pytest.skip("Symlinks not supported")
        
    default.sdk_storage_path = str(symlink_path)
    db_session.commit()

    try:
        service.delete_conversation(db_session, workspace.id, default.id)
        
        assert symlink_path.exists() is not service._can_pin_directory_fd()
        assert outside_dir.exists()
        assert (outside_dir / "safe.txt").exists()
    finally:
        shutil.rmtree(tmp_parent, ignore_errors=True)
def test_delete_refuses_foreign_symlink_storage_path(db_session):
    from app.db.workspace_models import Workspace

    workspace = Workspace(
        id="workspace-foreign-symlink",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    db_session.add(workspace)
    db_session.commit()

    tmp_parent = Path(__file__).resolve().parents[1] / ".pytest-tmp" / f"issue92-foreign-symlink-{uuid.uuid4().hex}"
    workspace_root = tmp_parent / workspace.id
    workspace_root.mkdir(parents=True)

    foreign_dir = tmp_parent / "foreign_dir"
    foreign_dir.mkdir(parents=True)

    service = WorkspaceCoreService()
    service._default_conversation_storage_path = lambda _workspace_id: str(workspace_root)

    default = service.ensure_initial_conversation(db_session, workspace.id)

    symlink_path = foreign_dir / "conversation_symlink"
    if hasattr(os, 'symlink'):
        try:
            os.symlink(str(workspace_root), str(symlink_path), target_is_directory=True)
        except OSError:
            pytest.skip("Symlink creation not permitted")
    else:
        pytest.skip("Symlinks not supported")
        
    default.sdk_storage_path = str(symlink_path)
    db_session.commit()

    try:
        service.delete_conversation(db_session, workspace.id, default.id)
        
        # Symlink itself is outside workspace_root, it must NOT be unlinked
        assert symlink_path.exists() and symlink_path.is_symlink()
    finally:
        shutil.rmtree(tmp_parent, ignore_errors=True)

def test_delete_handles_missing_and_locked_paths(db_session):
    from app.db.workspace_models import Workspace
    import os
    import stat
    import uuid
    import json
    import shutil
    from pathlib import Path
    workspace = Workspace(
        id="workspace-locked-storage",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    db_session.add(workspace)
    db_session.commit()

    tmp_parent = Path(__file__).resolve().parents[1] / ".pytest-tmp-locked" / f"issue92-lock-{uuid.uuid4().hex}"
    workspace_root = tmp_parent / workspace.id
    workspace_root.mkdir(parents=True)

    service = WorkspaceCoreService()
    service._default_conversation_storage_path = lambda _workspace_id: str(workspace_root)

    default = service.ensure_initial_conversation(db_session, workspace.id)

    # 1. Missing path shouldn't crash
    default.sdk_storage_path = str(workspace_root / "missing_dir")
    db_session.commit()
    service.delete_conversation(db_session, workspace.id, default.id)  # Should not raise

    # 2. Locked/read-only path shouldn't crash and should be removed if possible
    conv2 = service.ensure_initial_conversation(db_session, workspace.id)
    conv_dir = workspace_root / conv2.id
    conv_dir.mkdir(parents=True)
    ro_file = conv_dir / "readonly.txt"
    ro_file.write_text("read only", encoding="utf-8")

    # Make it read-only
    os.chmod(ro_file, stat.S_IREAD)

    conv2.sdk_storage_path = str(conv_dir)
    db_session.commit()

    try:
        service.delete_conversation(db_session, workspace.id, conv2.id)
        # Descriptor-pinned platforms remove it; other platforms retain it safely.
        assert conv_dir.exists() is not service._can_pin_directory_fd()
    finally:
        # Reset permissions if it failed to delete
        if ro_file.exists():
            os.chmod(ro_file, stat.S_IWRITE)
        shutil.rmtree(tmp_parent, ignore_errors=True)


def test_delete_survives_storage_inspection_race(db_session, monkeypatch):
    """A disappearing or locked target must not turn a durable delete into a 500."""
    from app.db.workspace_models import Workspace

    workspace = Workspace(
        id="workspace-storage-inspection-race",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    db_session.add(workspace)
    db_session.commit()

    tmp_parent = (
        Path(__file__).resolve().parents[1]
        / ".pytest-tmp"
        / f"issue92-inspection-race-{uuid.uuid4().hex}"
    )
    workspace_root = tmp_parent / workspace.id
    storage_target = workspace_root / "conversation-storage"
    storage_target.mkdir(parents=True)

    service = WorkspaceCoreService()
    service._default_conversation_storage_path = lambda _workspace_id: str(workspace_root)
    conversation = service.ensure_initial_conversation(db_session, workspace.id)
    conversation.sdk_storage_path = str(storage_target)
    db_session.commit()

    original_is_symlink = Path.is_symlink

    def inaccessible_target(path):
        if path == storage_target:
            raise PermissionError("storage target changed while being inspected")
        return original_is_symlink(path)

    monkeypatch.setattr(Path, "is_symlink", inaccessible_target)
    try:
        result = service.delete_conversation(db_session, workspace.id, conversation.id)

        assert result["deleted_conversation_id"] == conversation.id
        assert service.get_conversation(
            db_session, workspace.id, conversation.id
        ) is None
    finally:
        monkeypatch.setattr(Path, "is_symlink", original_is_symlink)
        shutil.rmtree(tmp_parent, ignore_errors=True)


def test_delete_does_not_follow_workspace_root_substitution(db_session, monkeypatch):
    """Pin cleanup to the original workspace root when its name is swapped mid-delete."""
    from app.db.workspace_models import Workspace

    workspace = Workspace(
        id="workspace-root-substitution",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({"criterio_completo": True}),
    )
    db_session.add(workspace)
    db_session.commit()

    tmp_parent = (
        Path(__file__).resolve().parents[1]
        / ".pytest-tmp"
        / f"issue92-root-substitution-{uuid.uuid4().hex}"
    )
    workspace_root = tmp_parent / workspace.id
    storage_target = workspace_root / "conversation-storage"
    storage_target.mkdir(parents=True)
    (storage_target / "expected.txt").write_text("remove me", encoding="utf-8")

    foreign_root = tmp_parent / "foreign-root"
    foreign_target = foreign_root / "conversation-storage"
    foreign_target.mkdir(parents=True)
    foreign_sentinel = foreign_target / "must-survive.txt"
    foreign_sentinel.write_text("foreign data", encoding="utf-8")

    service = WorkspaceCoreService()
    if not service._can_pin_directory_fd():
        pytest.skip("requires descriptor-pinned cleanup")
    service._default_conversation_storage_path = lambda _workspace_id: str(workspace_root)
    conversation = service.ensure_initial_conversation(db_session, workspace.id)
    conversation.sdk_storage_path = str(storage_target)
    db_session.commit()

    original_rmtree = shutil.rmtree
    displaced_root = tmp_parent / "displaced-workspace-root"
    swapped = False

    def substitute_root_then_remove(path, *args, **kwargs):
        nonlocal swapped
        if not swapped:
            swapped = True
            workspace_root.rename(displaced_root)
            foreign_root.rename(workspace_root)
        return original_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", substitute_root_then_remove)
    try:
        service.delete_conversation(db_session, workspace.id, conversation.id)

        assert swapped
        assert (
            workspace_root / "conversation-storage" / foreign_sentinel.name
        ).read_text(encoding="utf-8") == "foreign data"
    finally:
        monkeypatch.setattr(shutil, "rmtree", original_rmtree)
        shutil.rmtree(tmp_parent, ignore_errors=True)


def test_fallback_cleanup_fails_closed_and_preserves_foreign_sentinel(
    db_session, monkeypatch
):
    """Platforms without safe dir_fds must never use pathname recursive cleanup."""
    from app.db.workspace_models import Workspace

    workspace = Workspace(
        id="workspace-fallback-fail-closed",
        descricao_necessidade="necessidade",
        criterios_json=json.dumps({}),
    )
    db_session.add(workspace)
    db_session.commit()

    tmp_parent = (
        Path(__file__).resolve().parents[1]
        / ".pytest-tmp"
        / f"issue92-fallback-{uuid.uuid4().hex}"
    )
    workspace_root = tmp_parent / workspace.id
    storage_target = workspace_root / "conversation-storage"
    storage_target.mkdir(parents=True)
    (storage_target / "private.txt").write_text("retain safely", encoding="utf-8")
    foreign_target = tmp_parent / "foreign" / "conversation-storage"
    foreign_target.mkdir(parents=True)
    foreign_sentinel = foreign_target / "must-survive.txt"
    foreign_sentinel.write_text("foreign data", encoding="utf-8")

    service = WorkspaceCoreService()
    service._default_conversation_storage_path = lambda _workspace_id: str(workspace_root)
    conversation = service.ensure_initial_conversation(db_session, workspace.id)
    conversation.sdk_storage_path = str(storage_target)
    db_session.commit()

    def unexpected_path_isolation(*_args, **_kwargs):
        raise AssertionError("fallback must not isolate a pathname before cleanup")

    monkeypatch.setattr(service, "_can_pin_directory_fd", lambda: False)
    monkeypatch.setattr(os, "replace", unexpected_path_isolation)
    warnings = []
    monkeypatch.setattr(
        "app.workspace_core.service.logger.warning",
        lambda message, *args, **_kwargs: warnings.append(message % args),
    )
    try:
        result = service.delete_conversation(db_session, workspace.id, conversation.id)

        assert result["deleted_conversation_id"] == conversation.id
        assert storage_target.exists()
        assert foreign_sentinel.read_text(encoding="utf-8") == "foreign data"
        assert any(
            "secure directory handles with O_NOFOLLOW are unavailable" in message
            for message in warnings
        )
    finally:
        shutil.rmtree(tmp_parent, ignore_errors=True)
