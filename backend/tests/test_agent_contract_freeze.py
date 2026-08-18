"""
Mechanical enforcement for ADR-001: Agent as Replaceable Black Box.
Prevents accidental widening of the agent-platform contract.
"""
from dataclasses import fields
from app.domain.agent_contract import AgentEventType, AgentInputContext
from app.domain.tools import create_domain_tools
import inspect


def test_agent_event_type_members():
    """
    D1 Freeze: AgentEventType has exactly 7 members. 
    Adding one requires explicit review against ADR-001.
    """
    expected_members = {
        'THOUGHT', 'TOOL_CALL', 'TOOL_RESULT',
        'CHECKPOINT', 'MESSAGE', 'ARTIFACT', 'ERROR', 'PIPELINE_STEP'
    }
    actual_members = set(AgentEventType.__members__.keys())
    
    assert actual_members == expected_members, (
        f"Contract violation: AgentEventType members changed. "
        f"Expected {expected_members}, got {actual_members}. "
        f"Review ADR-001 before widening this enum."
    )


def test_agent_input_context_fields():
    """
    D1 Freeze: AgentInputContext has exactly these fields. 
    Adding one widens the contract for all future agents.
    """
    expected = {
        'workspace_id', 'workspace_type', 'descricao_necessidade', 'criterios',
        'maestro_instructions', 'user_message', 'chat_history', 'session_id',
        'tools', 'metadata'
    }
    actual = {f.name for f in fields(AgentInputContext)}
    
    assert actual == expected, (
        f"Contract violation: AgentInputContext fields changed. "
        f"Expected {expected}, got {actual}. "
        f"Review ADR-001 before widening this contract."
    )


def test_domain_tools_are_agent_agnostic():
    """
    D2 Freeze: create_domain_tools must not import from any agent service.
    Tools must remain blind to the agent implementation.
    """
    source = inspect.getsource(create_domain_tools)
    forbidden_imports = ['maestro_agent', 'MaestroAgentService', 'AgentProtocol']
    
    for forbidden in forbidden_imports:
        assert forbidden not in source, (
            f"Contract violation: tools.py depends on {forbidden}. "
            f"Domain tools must be agent-agnostic per ADR-001."
        )
