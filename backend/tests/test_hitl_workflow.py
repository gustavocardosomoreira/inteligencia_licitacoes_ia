import pytest
from app.domain.hitl import HitlCheckpointInterrupt, HitlState

def test_hitl_checkpoint_interrupt_creation():
    with pytest.raises(HitlCheckpointInterrupt) as exc_info:
        raise HitlCheckpointInterrupt(
            pergunta="Qual prazo aceitar?",
            opcoes=["30 dias", "60 dias"],
            checkpoint_id="cp_123",
            conversation_history=[{"role": "user", "content": "Olá"}],
            pending_tool_call_id="call_abc123"
        )
    
    err = exc_info.value
    assert err.pergunta == "Qual prazo aceitar?"
    assert err.opcoes == ["30 dias", "60 dias"]
    assert err.checkpoint_id == "cp_123"
    assert err.conversation_history == [{"role": "user", "content": "Olá"}]
    assert err.pending_tool_call_id == "call_abc123"

def test_hitl_state_serialization():
    state = HitlState(
        checkpoint_id="cp_123",
        pergunta="Qual prazo aceitar?",
        opcoes=["30 dias", "60 dias"],
        conversation_history=[{"role": "user", "content": "Olá"}],
        pending_tool_call_id="call_abc123"
    )
    json_str = state.model_dump_json()
    restored = HitlState.model_validate_json(json_str)
    
    assert restored.checkpoint_id == "cp_123"
    assert restored.pergunta == "Qual prazo aceitar?"
    assert restored.opcoes == ["30 dias", "60 dias"]
    assert restored.pending_tool_call_id == "call_abc123"
