import json
from datetime import datetime, timezone

from app.investigation.checkpoint_safety import safe_checkpoint_state_payload
from app.investigation.models import (
    CheckpointState,
    InvestigationCheckpointView,
    InvestigationSynthesisClaim,
)
from app.investigation.projection import InvestigationProjectionService


PRIVATE_VALUES = (
    "Bearer top-secret",
    "api_key=unit-test-provider-secret",
    '"provider_payload": {"request": "private"}',
)


def _checkpoint() -> InvestigationCheckpointView:
    state = CheckpointState(
        progress=(
            "Estado seguro",
            "Secretaria de Saúde",
            "Podemos conversar sobre secret, credential e signature sem bloquear o assunto.",
            "Contexto antes api_key=unit-test-provider-secret e contexto depois.",
            *PRIVATE_VALUES,
        ),
        decisions=(
            {"summary": "Decisão segura", "credential": "credential-value"},
        ),
        synthesis_claims=(
            InvestigationSynthesisClaim(
                text="Conclusão segura",
                evidence_refs=("evidence-1",),
                candidate_id=1,
                finding_ref="finding-1",
            ),
        ),
    )
    return InvestigationCheckpointView(
        id="checkpoint-1",
        investigation_id="investigation-1",
        workspace_id="workspace-1",
        sequence=1,
        schema_version=1,
        reason="turn_complete",
        mission="Comparar preços",
        state=state,
        trajectory_id=None,
        conversation_id=None,
        turn_id=None,
        created_at=datetime.now(timezone.utc),
    )


def test_checkpoint_persistence_payload_drops_private_values_and_unknown_state():
    payload = safe_checkpoint_state_payload(_checkpoint().state)
    encoded = json.dumps(payload, ensure_ascii=False)

    assert "Estado seguro" in encoded
    assert "Secretaria de Saúde" in encoded
    assert "Podemos conversar sobre secret" in encoded
    assert "Contexto antes" in encoded
    assert "contexto depois" in encoded
    assert "[redigido]" in encoded
    assert all(value not in encoded for value in PRIVATE_VALUES)
    assert "credential-value" not in encoded


def test_checkpoint_public_projection_reapplies_the_same_safety_boundary():
    payload = InvestigationProjectionService._checkpoint_payload(_checkpoint())
    encoded = json.dumps(payload, ensure_ascii=False, default=str)

    assert "Conclusão segura" in encoded
    assert "Secretaria de Saúde" in encoded
    assert "Podemos conversar sobre secret" in encoded
    assert "Contexto antes" in encoded
    assert "contexto depois" in encoded
    assert all(value not in encoded for value in PRIVATE_VALUES)
    assert "credential-value" not in encoded


def test_checkpoint_field_names_preserve_legitimate_secretaria():
    payload = safe_checkpoint_state_payload(
        {
            "decisions": (
                {
                    "secretaria": "Secretaria Municipal de Saúde",
                    "safeField": "permanece",
                },
            ),
            "unknown_top_level": "não deve atravessar a allowlist",
        }
    )

    assert payload["decisions"][0]["secretaria"] == "Secretaria Municipal de Saúde"
    assert payload["decisions"][0]["safeField"] == "permanece"
    assert "unknown_top_level" not in payload


def test_checkpoint_field_names_drop_sensitive_snake_kebab_and_camel_case():
    payload = safe_checkpoint_state_payload(
        {
            "decisions": (
                {
                    "nested": {
                        "provider_payload": "snake-provider",
                        "provider-payload": "kebab-provider",
                        "providerPayload": "camel-provider",
                        "api_key": "snake-api",
                        "api-key": "kebab-api",
                        "apiKey": "camel-api",
                        "chain_of_thought": "snake-reasoning",
                        "chain-of-thought": "kebab-reasoning",
                        "chainOfThought": "camel-reasoning",
                        "ordinaryField": "permanece",
                    }
                },
            )
        }
    )

    nested = payload["decisions"][0]["nested"]
    assert nested == {"ordinaryField": "permanece"}


def test_checkpoint_field_names_drop_sensitive_fully_lowercase_compact_variants():
    payload = safe_checkpoint_state_payload(
        {
            "decisions": (
                {
                    "nested": {
                        "apikey": "compact-api",
                        "providerpayload": "compact-provider",
                        "accesstoken": "compact-access",
                        "refreshtoken": "compact-refresh",
                        "clientsecret": "compact-client-secret",
                        "rawprovider": "compact-raw-provider",
                        "rawtool": "compact-raw-tool",
                        "toolargument": "compact-tool-argument",
                        "toolresult": "compact-tool-result",
                        "chainofthought": "compact-reasoning",
                        "hiddenreasoning": "compact-hidden-reasoning",
                        "secretaria": "Secretaria Municipal de Saúde",
                    }
                },
            )
        }
    )

    assert payload["decisions"][0]["nested"] == {
        "secretaria": "Secretaria Municipal de Saúde"
    }


def test_checkpoint_text_redaction_preserves_ordinary_secret_topic():
    ordinary = "O tópico secret da secretaria continua sendo texto ordinário."
    payload = safe_checkpoint_state_payload(
        {
            "progress": (
                ordinary,
                "Contexto antes api_key=unit-test-provider-secret e contexto depois.",
                "Token Bearer top-secret",
            )
        }
    )

    assert payload["progress"][0] == ordinary
    assert payload["progress"][1] == "Contexto antes [redigido] e contexto depois."
    assert payload["progress"][2] == "Token [redigido]"


def test_checkpoint_text_redacts_explicit_sensitive_assignments_in_place():
    samples = (
        "Antes password=provider-password depois",
        "Antes cookie: session=private-cookie depois",
        "Antes signature=private-signature depois",
        'Antes tool_result: {"answer": "private-tool-result"} depois',
        "Antes tool_result: private tool response body; depois",
        'Antes raw_provider_payload={"request": "private-provider-payload"} depois',
        'Antes raw tool payload: ["private", "tool", "payload"] depois',
        "Antes raw provider payload: private provider response body; depois",
        "Antes raw tool payload: private tool payload body; depois",
        'Antes hidden reasoning: "private internal reasoning" depois',
        "Antes hidden reasoning: private internal reasoning; depois",
    )

    payload = safe_checkpoint_state_payload({"progress": samples})

    assert payload["progress"] == [
        "Antes [redigido] depois",
        "Antes [redigido] depois",
        "Antes [redigido] depois",
        "Antes [redigido] depois",
        "Antes [redigido]; depois",
        "Antes [redigido] depois",
        "Antes [redigido] depois",
        "Antes [redigido]; depois",
        "Antes [redigido]; depois",
        "Antes [redigido] depois",
        "Antes [redigido]; depois",
    ]


def test_checkpoint_text_drops_raw_structured_payloads_with_sensitive_markers():
    raw_payloads = (
        '{"password": "private-password"}',
        '{"cookie": "private-cookie"}',
        '{"signature": "private-signature"}',
        '{"tool_result": {"answer": "private-tool-result"}}',
        '{"raw_provider_payload": {"request": "private-provider-payload"}}',
        '{"raw_tool_payload": {"result": "private-tool-payload"}}',
        '{"hidden_reasoning": "private internal reasoning"}',
    )

    payload = safe_checkpoint_state_payload(
        {"progress": ("texto seguro", *raw_payloads)}
    )

    assert payload["progress"] == ["texto seguro"]


def test_checkpoint_text_preserves_normal_sensitive_topic_discussion_without_values():
    ordinary = (
        "Discussão sobre secret, credential, signature, reasoning e a Secretaria de Saúde."
    )

    payload = safe_checkpoint_state_payload({"progress": (ordinary,)})

    assert payload["progress"] == [ordinary]
